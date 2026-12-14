// #40 depth_sink_fraction — "fell to half", "far behind" (ref 358.2-363.0 HALF, 467.0-469.9 sink vs rise; sample 33.04
// the North drops from 6 %H to a 1 %H slab). SINK-TO-FRACTION: the block (optionally rising first) drops to the new
// height in 0.25-0.5 s ease-in-out with a tiny settle, leaving a WHITE DASHED ghost outline (2 px, dash 10/8) + a pale
// translucent cream ghost prism (~25 %) at the old height. SINK (to_pct < 0): the region drops BELOW the map (~35 px):
// pit walls #3E0A05 -> #5A120A on the upper edges, the coast rim stays at map level. The word ("HALF") is camtext's.
// beat: {t (drop start), target, role|color, from_pct:6 | from_px, to_pct:1 | fraction:0.5 | to_px (negative = pit),
//        rise_t:null (the block rises 0 -> from over 0.9 s from rise_t; else it stands at `from` from t - 0.001),
//        dur:0.35, ease:'inOutCubic', settle:0.03, ghost:true, ghost_color:'#fff3d6', ghost_alpha:0.25, dash:[10,8],
//        rim_px:2.5, flat_fill:true, until:null, retract:0.3, id:null, layer:30 (same as extrusions: painter order), sfx:'WHOOSH' + 'THUD' | false, db:-10,
//        block outline: close_px:5, smooth_px:1.5, simplify_px:0.8, min_island_pct:1.5, min_island_px:0, scale_t:t (see depth_extrude)}
// GHOST (ref HALF 360.0): the old top face stays as a translucent cream SHEET (ghost_alpha .25) at the old height over the
// sunk block + the map behind, white dashed outline + dashed vertical silhouette edges down to the new top.
// Sound: rise (rise_t) WHOOSH + THUD on settle; drop WHOOSH + THUD on the landing (DEVICE_LIBRARY appendix #40).
import { keysOf, roleColour, wallColour, regionShape, mapLayer, projectPolys, drawBlock, drawGhost, screenBox, publish, eRise, blockPolys, scaleRowAlpha } from './_mapdepth.js';

export async function create(beat, ctx) {
  const keys = keysOf(beat.target), shape = await regionShape(ctx, keys[0], beat);
  if (!shape) { console.warn(`depth_sink_fraction: no shape for ${keys[0]}`); return null; }
  const L = mapLayer(ctx, beat.layer ?? 30);
  const H0 = beat.from_px ?? (beat.from_pct ?? 6) / 100 * 1080;
  const H1 = beat.to_px ?? (beat.fraction != null ? H0 * beat.fraction : (beat.to_pct ?? 1) / 100 * 1080);
  const dur = beat.dur ?? 0.35, st = beat.settle ?? 0.03, t0 = beat.rise_t ?? null;
  const id = beat.id || `sink:${keys[0]}`;
  if (beat.sfx !== false) {
    ctx.sfx(beat.sfx || 'WHOOSH', beat.t - 0.1, beat.db ?? -12); ctx.sfx('THUD', beat.t + dur, (beat.db ?? -12) - 2);
    if (t0 != null) { ctx.sfx(beat.sfx || 'WHOOSH', t0 - 0.1, (beat.db ?? -12) + 1); ctx.sfx('THUD', t0 + 0.9 * 0.45, (beat.db ?? -12) - 1); }   // the rise ('ahead')
  }
  const bpolys = blockPolys(ctx, shape, beat.scale_t ?? beat.t, { close_px: beat.close_px ?? 5, smooth_px: beat.smooth_px ?? 1.5,
    simplify_px: beat.simplify_px ?? 0.8, min_island_pct: beat.min_island_pct ?? 1.5, min_island_px: beat.min_island_px ?? 0 });
  let Dnow = 0;
  return {
    pre() { L.begin(); },
    late() {
      if (beat.outline_keep !== true && Dnow !== 0) for (const k of keys) scaleRowAlpha(ctx, k, 2, 1 - Math.min(1, Math.abs(Dnow) / 20));
      L.flush();
    },
    update(t) {
      const start = t0 != null ? t0 : beat.t - 1e-3;
      Dnow = 0;
      if (t < start) return;
      let D;
      if (t < beat.t) D = t0 != null ? H0 * eRise((t - t0) / 0.9) : H0;
      else {
        const u = (t - beat.t) / dur;
        D = u < 1 ? H0 + (H1 - H0) * ctx.ease(beat.ease || 'inOutCubic', u) * (1 + st)
          : H1 - (H1 - H0) * st * (1 - ctx.util.eiosine(Math.min(1, (u - 1) * dur / 0.15)));
      }
      let fade = 1;
      if (beat.until != null && t > beat.until) {
        const r = Math.min(1, (t - beat.until) / (beat.retract ?? 0.3));
        D *= 1 - ctx.util.ei3(r); fade = 1 - r;
      }
      if (fade <= 0) return;
      const top = roleColour(beat, ctx.map.uniforms.uSkin.value);
      if (beat.flat_fill !== false) for (const k of keys) { ctx.map.setFill(k, top, fade); ctx.map.raw.setFlat(k, 1); }
      Dnow = D;
      const sp = projectPolys(ctx, bpolys, 1.0, 0), sb = screenBox(sp);
      publish(ctx, id, { top: { x: sb.cx, y: sb.cy - D }, right: { x: sb.x1, y: (sb.y0 + sb.y1) / 2 - D }, left: { x: sb.x0, y: (sb.y0 + sb.y1) / 2 - D },
        ghostTop: { x: sb.cx, y: sb.cy - H0 }, depth: D, t });
      L.queue(sb.y1, g => {
        if (Math.abs(D) >= 0.5) drawBlock(g, sp, D, { top, wallTop: beat.wall || wallColour(top), rimPx: beat.rim_px ?? 2.5, rimAlpha: Math.min(1, Math.abs(D) / 10) });
        // ghost at the old height (grows in with the drop)
        if (beat.ghost !== false && t >= beat.t && H0 > Math.max(D, 0) + 1) {
          const ga = Math.min(1, (t - beat.t) / (dur * 0.6)) * fade;
          drawGhost(g, sp, Math.max(D, 0), H0, { color: beat.ghost_color || '#fff3d6', alpha: (beat.ghost_alpha ?? 0.25) * ga, dash: beat.dash || [10, 8], pxScale: ctx.pxScale });
        }
      });
    },
    dispose() {},
  };
}
