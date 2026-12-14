// MERIDIAN basemap: draws the finished dark-satellite tiles (composed in Python by meridian/basemap.py).
// Two adjacent levels are drawn every frame and cross-faded on the fractional zoom, so a long zoom never "pops".
// Tiles load on demand (await before drawing -> deterministic) and live in an LRU of decoded bitmaps.
import { TILE } from './camera.js';
import { smooth } from './ease.js';

export class Basemap {
  constructor(spec) {
    this.url = spec.url;                    // ".../{z}/{x}/{y}.jpg"
    this.zmin = spec.zmin ?? 0;
    this.zmax = spec.zmax ?? 12;
    this.bias = spec.bias ?? 0.6;           // >0 draws a finer level than the zoom (crisper, slightly downsampled)
    this.fallback = spec.fallback || '#0b1015';
    this.cache = new Map();                 // key -> ImageBitmap | null (missing)
    this.order = [];
    this.limit = spec.cacheTiles ?? 900;
    this.misses = 0;
  }

  _key(z, x, y) { return `${z}/${x}/${y}`; }

  async _load(z, x, y) {
    const k = this._key(z, x, y);
    if (this.cache.has(k)) return this.cache.get(k);
    const u = this.url.replace('{z}', z).replace('{x}', x).replace('{y}', y);
    let bm = null;
    try {
      const r = await fetch(u);
      if (r.ok) bm = await createImageBitmap(await r.blob());
    } catch (e) { bm = null; }
    if (!bm) this.misses++;
    this.cache.set(k, bm);
    this.order.push(k);
    while (this.order.length > this.limit) {
      const old = this.order.shift();
      const b = this.cache.get(old);
      if (b && b.close) b.close();
      this.cache.delete(old);
    }
    return bm;
  }

  // visible tile ranges of level L for projector P (with rotation: use the screen corners' bounding box)
  _range(P, L) {
    const n = 2 ** L;
    const W = P.W, H = P.H, pad = 2;
    const cs = [[0, 0], [W, 0], [0, H], [W, H]].map(([x, y]) => P.inv(x, y));
    const mxs = cs.map(([lon]) => (lon + 180) / 360);
    const mys = cs.map(([, lat]) => {
      const l = Math.max(-85.05, Math.min(85.05, lat)) * Math.PI / 180;
      return (1 - Math.log(Math.tan(Math.PI / 4 + l / 2)) / Math.PI) / 2;
    });
    // unwrap longitudes around the camera centre
    const c = P.s.mx;
    const ux = mxs.map((m) => { let d = m - c; if (d > 0.5) d -= 1; if (d < -0.5) d += 1; return c + d; });
    const x0 = Math.floor(Math.min(...ux) * n) - 1, x1 = Math.floor(Math.max(...ux) * n) + 1;
    const y0 = Math.max(0, Math.floor(Math.min(...mys) * n) - 1), y1 = Math.min(n - 1, Math.floor(Math.max(...mys) * n) + 1);
    void pad;
    return { n, x0, x1, y0, y1 };
  }

  levels(P) {
    const f = Math.max(this.zmin, Math.min(this.zmax, P.s.z + this.bias));
    const A = Math.max(this.zmin, Math.min(this.zmax, Math.floor(f)));
    const B = Math.min(this.zmax, A + 1);
    const a = B === A ? 0 : smooth((f - A - 0.15) / 0.7);    // fade the finer level in over the middle of the octave
    return { A, B, a };
  }

  needed(P) {
    const { A, B, a } = this.levels(P);
    const out = [];
    for (const L of (a > 0.001 ? [A, B] : [A])) {
      const r = this._range(P, L);
      for (let x = r.x0; x <= r.x1; x++) for (let y = r.y0; y <= r.y1; y++) out.push([L, ((x % r.n) + r.n) % r.n, y, x]);
    }
    return out;
  }

  async prepare(P) {
    const need = this.needed(P);
    await Promise.all(need.map(([L, x, y]) => this._load(L, x, y)));
  }

  _drawLevel(g, P, L, alpha) {
    if (alpha <= 0.001) return;
    const r = this._range(P, L);
    const s = P.s;
    const k = TILE * 2 ** s.z;                       // world px at this zoom
    const tpx = k / r.n;                             // screen px per tile
    g.save();
    g.globalAlpha = alpha;
    g.imageSmoothingEnabled = true;
    g.imageSmoothingQuality = 'high';
    g.translate(P.W / 2 + s.ox, P.H / 2 + s.oy);
    g.rotate(s.rot * Math.PI / 180);
    for (let x = r.x0; x <= r.x1; x++) {
      for (let y = r.y0; y <= r.y1; y++) {
        const bm = this.cache.get(this._key(L, ((x % r.n) + r.n) % r.n, y));
        if (!bm) continue;
        const sx = (x / r.n - s.mx) * k, sy = (y / r.n - s.my) * k;
        // overdraw by a hair so tile seams never show the level below as a grid
        g.drawImage(bm, sx - 0.25, sy - 0.25, tpx + 0.5, tpx + 0.5);
      }
    }
    g.restore();
  }

  draw(g, P) {
    const { A, B, a } = this.levels(P);
    g.fillStyle = this.fallback;
    g.fillRect(0, 0, P.W, P.H);
    // a coarse level first: covers any tile that failed to load
    if (A > this.zmin) this._drawLevel(g, P, Math.max(this.zmin, A - 2), 1);
    this._drawLevel(g, P, A, 1);
    if (B !== A) this._drawLevel(g, P, B, a);
  }

  async prepareCoarse(P) {
    const { A } = this.levels(P);
    if (A > this.zmin) {
      const L = Math.max(this.zmin, A - 2), r = this._range(P, L);
      const jobs = [];
      for (let x = r.x0; x <= r.x1; x++) for (let y = r.y0; y <= r.y1; y++) jobs.push(this._load(L, ((x % r.n) + r.n) % r.n, y));
      await Promise.all(jobs);
    }
  }
}
