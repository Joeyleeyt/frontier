// #28 fill_tile_wave — parcels / paddy tiles flood a region (ref 294.8-296.0, 325.8-326.4, 555.2-556.2; sample 28.88
// paddy tiles N->S across the South). Empty grid lines first, then square cells switch on by distance from 1-2 seeds
// (or as a straight front from one side); the front 2-3 cells deep is WHITE, behind settles to the colour (@75-85 %)
// with 2 px gaps (or 1 px dark lines). ~600 cells in 0.8-1.2 s; '3 in 4' variant: bare:0.25. Cells live in world space
// (map-anchored), sized in screen px at the beat start.
// beat: {t, target, role|color ('#dcbb44' yellow parcels, 'paddy' = #86b84a), alpha:.82, cell_px:18 (13-26),
//        seeds:[{lon,lat}] | from:'north'|'south'|'east'|'west' (straight front; default 'north'), dur:1.0 (front reaches
//        the far edge), stagger:0.04 (per-cell random delay), front_cells:2.5, rot:0 (deg; Virginia plots -15),
//        gap_px:2, grid:{alpha:.45, px:1, color:'#6b5a2a', lead:0.25 (s before the first cell)} | false, bare:0,
//        under:null | {color, alpha}, until:null, out:0.5, sfx:'TICKS', db:-16}
import { keysOf, roleColour, regionShape, shapeBox, shapeCentroid, llAt, unitsPerPx } from './_mapdepth.js';

export async function create(beat, ctx) {
  const keys = keysOf(beat.target), shape = await regionShape(ctx, keys[0], beat);
  if (!shape) { console.warn(`fill_tile_wave: no shape for ${keys[0]}`); return null; }
  const upp = unitsPerPx(ctx, beat.t), cell = (beat.cell_px ?? 18) * upp;
  const [x0, y0, x1, y1] = shapeBox(shape), cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  let seeds, off = 0, reach;
  const ss = (beat.seeds || []).map(s => llAt(ctx, s)).filter(Boolean);
  if (ss.length) {
    seeds = ss.slice(0, 2).map(s => { const p = ctx.ll2w(s.lon, s.lat); return [p.x, p.y]; });
    reach = 0;
    for (const poly of shape.polys) for (const [x, y] of poly[0]) reach = Math.max(reach, Math.min(...seeds.map(s => Math.hypot(x - s[0], y - s[1]))));
  } else {                                     // straight front: a seed far away on that side
    const from = beat.from || 'north', BIG = 50 * Math.max(x1 - x0, y1 - y0);
    const d = { north: [0, 1], south: [0, -1], east: [1, 0], west: [-1, 0] }[from] || [0, 1];
    const half = Math.abs(d[0]) ? (x1 - x0) / 2 : (y1 - y0) / 2;
    seeds = [[cx + d[0] * (BIG + half), cy + d[1] * (BIG + half)]];
    off = BIG; reach = 2 * half;               // distances run BIG .. BIG + 2 half
  }
  const dur = beat.dur ?? 1.0, speed = reach / Math.max(dur, 1e-3);
  const alpha = beat.alpha ?? 0.82, frontS = (beat.front_cells ?? 2.5) * cell / speed;
  const grid = beat.grid === false ? null : Object.assign({ alpha: 0.45, px: 1, color: '#6b5a2a', lead: 0.25 }, beat.grid || {});
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'TICKS', beat.t + 0.05, beat.db ?? -16);
  return {
    update(t) {
      const lead = grid ? grid.lead : 0;
      if (t < beat.t - lead) return;
      let fade = 1;
      if (beat.until != null) fade = 1 - Math.max(0, Math.min(1, (t - beat.until) / (beat.out ?? 0.5)));
      if (fade <= 0) return;
      const col = (beat.color || beat.role) ? roleColour(beat, ctx.map.uniforms.uSkin.value) : '#dcbb44';
      const tau = t - beat.t + off / speed;     // straight fronts: the far seed's offset is folded into the clock
      const ga = grid ? grid.alpha * Math.min(1, (t - beat.t + lead) / Math.max(lead, 0.05)) * fade : 0;
      for (const k of keys) {
        ctx.map.setFill(k, col, alpha * fade);
        ctx.map.raw.setReveal(k, { mode: 'tiles', seeds, cell, rot: beat.rot || 0, speed, jitter: beat.stagger ?? 0.04,
          tau, front: frontS, bare: beat.bare || 0, gap_px: beat.gap_px ?? 2, grid_alpha: ga, grid_px: grid ? grid.px : 1,
          line: grid ? grid.color : '#6b5a2a', rim: beat.front_color || '#ffffff',
          under: beat.under ? [beat.under.color || beat.under, (beat.under.alpha ?? 0.85) * fade] : null });
      }
    },
    dispose() {},
  };
}
