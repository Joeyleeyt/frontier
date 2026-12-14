// device 'icon_noun_stagger' (DEVICE_LIBRARY 63): ONE icon class per spoken noun, `count` copies spread over a region
// (Poisson-disc inside a pack region polygon, seeded) or on an explicit list of lon/lats, popping one after the other in
// a SPATIAL sweep (W-E, E-W, N-S, S-N, clockwise ring, or by distance from `from`) — never random time.
// Each copy = a full sticker (rim + separate shadow), entry pop by default. One soft pop sound per class. README_chars.md.
import { Sticker, anchor, sizeAt, exitTime, exitKind, exitAt, entryAt, orderAt, regionPolys, scatter, sweepSort, ground3d } from '../lib/sticker.js';

export async function create(beat, ctx) {
  const n = beat.count ?? 5, stag = beat.stagger ?? 0.08, size = beat.size ?? 80, entry = beat.entry || 'pop';
  let pts = (beat.points || []).map(p => Array.isArray(p) ? { lon: p[0], lat: p[1] } : p);
  if (!pts.length && beat.region) {
    const polys = Array.isArray(beat.region) ? [beat.region.map(([lon, lat]) => { const w = ctx.ll2w(lon, lat); return [w.x, w.y]; })] : await regionPolys(ctx, beat.region);
    if (!polys) throw new Error(`icon_noun_stagger: region ${beat.region} not in any stage pack`);
    pts = scatter(polys, beat.avoid ? n * 3 : n, ctx.rnd, { spacing: (beat.spacing ?? 0.8) / (beat.avoid ? 1.6 : 1), margin: beat.margin ?? 0 }).map(p => ctx.w2ll(p.x, p.y));
    for (const a of [].concat(beat.avoid || [])) {          // keep clear of a character / label: [{lon, lat, r_km}]
      pts = pts.filter(p => Math.hypot((p.lon - a.lon) * Math.cos(a.lat * Math.PI / 180), p.lat - a.lat) * 111 > (a.r_km ?? 80));
    }
    pts = pts.slice(0, n);
  }
  if (!pts.length && beat.at) {                             // ring / cluster around a point: `radius_km`
    const c = beat.at, R = (beat.radius_km ?? 60) / 111;
    for (let i = 0; i < n; i++) { const a = i / n * Math.PI * 2 - Math.PI / 2, r = beat.layout === 'ring' ? R : R * Math.sqrt((i + .5) / n);
      pts.push({ lon: c.lon + Math.cos(a) * r / Math.cos(c.lat * Math.PI / 180), lat: c.lat - Math.sin(a) * r }); }
  }
  pts = sweepSort(pts, beat.sweep || 'W-E', beat.from);
  const order = beat.order ?? orderAt(beat.t, beat._i);
  const icons = [].concat(beat.icon);
  const st = await Promise.all(pts.map((p, i) => Sticker.create(ctx, icons[i % icons.length], size, order + i * 0.002,
    { blob: beat.blob !== false, smoke: beat.smoke ?? 'auto', seed: i })));
  const land = ({ drop: 5, slam: 2, rise: 3, pop: 4, ghost: 3, grow: 6 }[entry] ?? 0) / 30;   // smoke wisps start on landing
  const tx = exitTime(ctx, beat), xk = exitKind(beat);
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'POP', beat.t + 0.05, beat.db ?? -14);
  return {
    update(t, f) {
      const X = exitAt(xk, t, tx, beat.out_dur);
      const s0 = sizeAt(ctx, beat, size, f, beat.law ?? 1, 10, 500);
      pts.forEach((p, i) => {
        const u = t - beat.t - i * stag, S = st[i];
        if (u < 0 || t > tx + 0.5) { S.hide(); return; }
        const q = anchor(ctx, p, t, f); if (!q.ok) { S.hide(); return; }
        const e = entryAt(entry, u, beat);
        S.draw({ x: q.x, y: q.y, size: s0, pivot: e.pivot || (beat.pivot === 'bottom' ? 'bottom' : 'center'), sx: (e.sx ?? 1) * X.s, sy: (e.sy ?? 1) * X.s * X.sy,
                 rot: e.rot, alpha: (e.a ?? 1) * X.a, dy: (e.dy || 0) + X.dy, lift: e.lift, glass: e.glass, bias: e.bias,
                 ground: ground3d(f), smokeT: u - land });
      });
    },
    dispose() { st.forEach(s => s.dispose()); },
  };
}
