// #23 fill_flood_point — a disc of the new colour grows from a seed, clipped to the region, soft lighter 10-15 px rim
// at the front; two seeds merge (white fuzzy 12 px rims). Old fill stays underneath until covered ('under').
// Timing: radius ease-out, full region in 0.4-0.5 s (two seeds ~1.0 s). Ref 9.2-9.9, 15.0-15.4, 294.8-295.8.
// beat: {t, target: key (region / group / country a3), role|color, alpha:.88, seed:{lon,lat} | seeds:[{lon,lat},{lon,lat}]
//        (default: the region's centroid), dur:0.4 (0.9 with two seeds), ease:outQuad (default), rim_px:12, rim:'#ffffff',
//        rim_amt:.65, under:null | {color, alpha} (old fill under the flood), hide_borders:false, glow:null | '#hex'
//        (outer glow of the finished fill), until:null, out:0.5, sfx:false | 'SHIMMER', db:-12}
import { keysOf, roleColour, regionShape, shapeCentroid, llAt } from './_mapdepth.js';

export async function create(beat, ctx) {
  const keys = keysOf(beat.target), key = keys[0];
  const shape = await regionShape(ctx, key, beat);
  let seeds = (beat.seeds || (beat.seed ? [beat.seed] : [])).map(s => llAt(ctx, s)).filter(Boolean).map(s => { const p = ctx.ll2w(s.lon, s.lat); return [p.x, p.y]; });
  if (!seeds.length && shape) seeds = [shapeCentroid(shape)];
  if (!seeds.length) { console.warn(`fill_flood_point: no seed / shape for ${key}`); seeds = [[0, 0]]; }
  seeds = seeds.slice(0, 2);
  // radius that covers the whole region from the nearest seed (+3 %)
  let R = beat.radius_km ? beat.radius_km * ctx.util.unitsPerKm(ctx.w2ll(seeds[0][0], seeds[0][1]).lat) : 0;
  if (!R && shape) {
    for (const poly of shape.polys) for (const [x, y] of poly[0]) R = Math.max(R, Math.min(...seeds.map(s => Math.hypot(x - s[0], y - s[1]))));
    R *= 1.03;
  }
  const dur = beat.dur ?? (seeds.length > 1 ? 0.9 : 0.4), alpha = beat.alpha ?? 0.88;
  if (beat.sfx) ctx.sfx(beat.sfx, beat.t + 0.05, beat.db ?? -12);
  return {
    update(t) {
      const tau = t - beat.t;
      if (tau < 0) return;
      let fade = 1;
      if (beat.until != null) fade = 1 - Math.max(0, Math.min(1, (t - beat.until) / (beat.out ?? 0.5)));
      if (fade <= 0) return;
      const col = roleColour(beat, ctx.map.uniforms.uSkin.value);
      for (const k of keys) {
        ctx.map.setFill(k, col, alpha * fade);
        if (beat.hide_borders) ctx.map.raw.setBorderHide(k, fade);
      }
      const p = Math.min(1, tau / dur);
      if (p < 1 || tau < dur + 0.12) {             // still flooding: reveal field (radial, world units)
        const e = beat.ease ? ctx.ease(beat.ease, p) : 1 - (1 - p) * (1 - p);       // outQuad: ref 15.1/.2/.3 = 35/75/95 %
        const r = R * e * (p >= 1 ? 1.2 : 1);
        const un = beat.under ? [beat.under.color || beat.under, beat.under.alpha ?? 0.85] : null;
        for (const k of keys) ctx.map.raw.setReveal(k, { mode: 'radial', seeds, radius: Math.max(r, 1e-6), rim_px: beat.rim_px ?? 12,
          rim: beat.rim || '#ffffff', rim_amt: (beat.rim_amt ?? 0.65) * (1 - Math.max(0, (tau - dur) / 0.12)), under: un ? [un[0], un[1] * fade] : null });
      }
      if (beat.glow && p >= 1) for (const k of keys) ctx.map.raw.setGlow(k, beat.glow, 0.6 * fade * Math.min(1, (tau - dur) / 0.2));
    },
    dispose() {},
  };
}
