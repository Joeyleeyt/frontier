// device 'amb_sparkles' (DEVICE_LIBRARY 99, STYLE_BIBLE 5f): 4-point white stars 14-22 px (thin arms + soft glow)
// that twinkle scale 0 -> 1 -> 0 over 0.6-0.8 s with a slight rotation, random phase, then rest and re-appear at a new
// spot. mode 'ocean': near-coast OCEAN only (≈1 per 150x150 px, none on land; sea test on the stage/world elevation),
// both skins. mode 'value': around a treasure / winner / counter (`at` or `on` a sticker id, radius px). README_chars.md.
import { Shape, anchor, REG, exitTime, seg, ORDER } from '../lib/sticker.js';

function elevAt(ctx, lon, lat) {                           // metres (0 at sea), or null outside every pack
  const M = ctx.map.raw, w = ctx.ll2w(lon, lat);
  for (const p of [M.detail, M.stage, M.world]) if (p && p.ce) { const e = p.elevAtW(p === M.world ? ((w.x % 1000) + 1000) % 1000 : w.x, w.y); if (e != null) return e; }
  return null;
}
export function create(beat, ctx) {
  const mode = beat.mode || 'ocean', n = beat.count ?? 8, tx = exitTime(ctx, beat);
  const sz = beat.size || [14, 22], tw = beat.twinkle || [0.6, 0.8], rest = beat.rest || [0.3, 1.2];
  let cand = [];
  if (mode === 'ocean') {                                  // candidates: sea points with land within coast_km
    const a = beat.area || [beat.at.lon - 2, beat.at.lat - 1.5, beat.at.lon + 2, beat.at.lat + 1.5], ck = (beat.coast_km ?? 60) / 111;
    for (let i = 0; i < 1600 && cand.length < n * 6; i++) {
      const lon = a[0] + (a[2] - a[0]) * ctx.rnd(), lat = a[1] + (a[3] - a[1]) * ctx.rnd(), e = elevAt(ctx, lon, lat);
      if (e == null || e > 0.5) continue;
      let coast = false;
      for (let j = 0; j < 8 && !coast; j++) { const an = j / 8 * Math.PI * 2, e2 = elevAt(ctx, lon + Math.cos(an) * ck / Math.cos(lat * Math.PI / 180), lat + Math.sin(an) * ck); if (e2 > 2) coast = true; }
      if (coast) cand.push({ lon, lat });
    }
    if (!cand.length) console.warn('amb_sparkles: no near-coast ocean in the area');
  }
  const S = Array.from({ length: n }, (_, i) => ({ q: new Shape(ctx, beat.order ?? (mode === 'value' ? ORDER.sparkle : ORDER.sparkle - 100) + i * 0.001),
    ph: ctx.rnd() * 2, tw: tw[0] + (tw[1] - tw[0]) * ctx.rnd(), rs: rest[0] + (rest[1] - rest[0]) * ctx.rnd(), seed: Math.floor(ctx.rnd() * 9973) }));
  if (mode === 'value' && beat.sfx !== false) ctx.sfx(beat.sfx || 'TICKS', beat.t + 0.1, beat.db ?? -20);
  const hash = (a, b) => { const v = Math.sin(a * 127.1 + b * 311.7) * 43758.5453; return v - Math.floor(v); };
  return {
    update(t, f) {
      const fadeIn = seg(t, beat.t, beat.t + 0.3), fadeOut = 1 - seg(t, tx, tx + 0.3);
      S.forEach((s, i) => {
        const per = s.tw + s.rs, u = t - beat.t + s.ph * per, cyc = Math.floor(u / per), v = u - cyc * per;
        if (t < beat.t || t > tx + 0.3 || v > s.tw || (mode === 'ocean' && !cand.length)) { s.q.hide(); return; }
        const h1 = hash(s.seed, cyc), h2 = hash(cyc, s.seed + 7), sc = Math.sin(Math.PI * v / s.tw);
        let p;
        if (mode === 'ocean') { p = anchor(ctx, cand[Math.floor(h1 * cand.length)], t, f); }
        else {
          const c = beat.on && REG.get(beat.on) ? REG.get(beat.on).pos(t, f) : anchor(ctx, beat.at, t, f), R = beat.radius ?? 90;
          const an = h1 * Math.PI * 2, rr = R * (.45 + .55 * Math.sqrt(h2)); p = { x: c.x + Math.cos(an) * rr, y: c.y + Math.sin(an) * rr * .8, ok: c.ok };
        }
        if (!p.ok) { s.q.hide(); return; }
        const size = sz[0] + (sz[1] - sz[0]) * h2;
        s.q.place({ kind: 'star', x: p.x, y: p.y, r: size / 2 * sc, w: Math.max(1.1, size * .07), glowA: .55, color: beat.color || '#ffffff',
                    alpha: (beat.alpha ?? 0.95) * fadeIn * fadeOut, spin: (h1 - .5) * 30 + 25 * v / s.tw });
      });
    },
    dispose() { S.forEach(s => s.q.dispose()); },
  };
}
