// #135 fill_inside_zone_dim — everything on ONE side of a polyline goes dull (sat x0.3, lum x0.75) in 0.2 s with a
// 2 %W feathered edge along the line (ref 181.6-187.2, the mita line). Not per country: map pixels by signed distance.
// Releases on the next whip (give `until`).
// beat: {t, path: 'parallel:38' | {parallel, from, to} | [[lon,lat],..] | {border:['KOR','PRK']}, side:'north'|'south'|
//        'east'|'west'|'left'|'right' (of the line, default 'north'), sat:0.3, lum:0.75, feather_pct:2, dur:0.2,
//        water:0.5 (share of the effect on sea/lakes), until:null, out:0.2, extend_deg:60 (ends extended past the frame)}
import { resolvePath } from './_mapdepth.js';

export async function create(beat, ctx) {
  let pts = await resolvePath(ctx, beat.path || 'parallel:38', beat);
  if (pts.length < 2) { console.warn('fill_inside_zone_dim: empty path'); return null; }
  // keep <= 24 points, extend both ends along their direction so the half-plane reaches past the frame
  while (pts.length > 24) pts = pts.filter((p, i) => i % 2 === 0 || i === pts.length - 1);
  const ext = (a, b) => { const dx = a[0] - b[0], dy = a[1] - b[1], L = Math.hypot(dx, dy) || 1, k = (beat.extend_deg ?? 60) / 360 * 1000; return [a[0] + dx / L * k, a[1] + dy / L * k]; };
  pts = [ext(pts[0], pts[1])].concat(pts, [ext(pts[pts.length - 1], pts[pts.length - 2])]).slice(0, 24);
  // side: +1 = left of the travel direction (world Y north): for a W->E line left = north
  const dirE = pts[pts.length - 1][0] >= pts[0][0], dirN = pts[pts.length - 1][1] >= pts[0][1];
  const sd = String(beat.side ?? 'north').toLowerCase();
  let side = sd === 'left' ? 1 : sd === 'right' ? -1 : sd === 'north' ? (dirE ? 1 : -1) : sd === 'south' ? (dirE ? -1 : 1)
    : sd === 'west' ? (dirN ? 1 : -1) : sd === 'east' ? (dirN ? -1 : 1) : (+beat.side || 1);
  const feather = (beat.feather_pct ?? 2) / 100 * 1920;
  return {
    update(t) {
      if (t < beat.t) return;
      let p = ctx.util.eo3(Math.min(1, (t - beat.t) / (beat.dur ?? 0.2)));
      if (beat.until != null) p *= 1 - Math.max(0, Math.min(1, (t - beat.until) / (beat.out ?? 0.2)));
      if (p <= 0) return;
      ctx.map.raw.setZone(pts, { side, feather, amount: p, sat: beat.sat ?? 0.3, lum: beat.lum ?? 0.75, water: beat.water ?? 0.5 });
    },
    dispose() {},
  };
}
