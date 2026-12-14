// #39 depth_extrude — the country becomes a block (ref 33.27-34.5 x8, 498.8-499.4, 576.8-577.2; sample 2.5 South 19 %H,
// North 2 %H red slab). OBLIQUE screen-space shear: the top face shifts straight UP on screen (walls hang straight down
// under any roll), walls = stacked copies every 2 px graded from the wall colour (#E0B400 yellow / #8B1A0A red) to ~40 %
// at the base with faint banding, flat top in the fill colour + white 2-3 px rim (+ white internal borders of a group).
// Rise 0.9 s outExpo-like (50 % at 0.15 s) to +2 %, settle back; retract 0.3 s ease-in (no bounce), then the fill fades.
// Heights are SYMBOLIC (x8 = 19 %H, +1/4 = 9 %H, trio 4-5 %H). Publishes ctx.scene.userData.anchors[id] every frame
// ({top, right, left, depth}) so a numeral (#76) / character can sit on or beside the block.
// beat: {t, target, role|color, height_pct:19 | height_px, dur:0.9, settle:0.02, ease:'rise' | Penner name,
//        rim_px:2.5, wall:null (#hex top of the wall), wall_base:null, flat_fill:true (map fill under it, no relief),
//        fill_alpha:1, inner:true (white member borders on the top of a group), until:null (retract start),
//        retract:0.3, fill_out:0.3, id:null (anchor id; default 'extrude:<target>'), layer:30,
//        sfx:'WHOOSH' + 'THUD' | false, db:-10,
//        BLOCK OUTLINE (fix-mapdepth): close_px:5 (bays narrower than ~2x fill in, coastal islets merge), smooth_px:1.5,
//        simplify_px:0.8, min_island_pct:1.5 (blobs below this share of the area stay FLAT map fill, like Alaska beside the
//        ref x8 block), min_island_px:0 (also drop blobs below this screen area), scale_t:t+dur (camera time the outline
//        is fitted to), banding:0 (wall stripe amplitude), outline_keep:false (the map-level white outline of the region
//        fades out as the block rises - else islands left on the map keep white scribble rims at the wall base)}
import { keysOf, roleColour, wallColour, regionShape, mapLayer, projectPolys, drawBlock, screenBox, publish, eRise, blockPolys, scaleRowAlpha } from './_mapdepth.js';

export async function create(beat, ctx) {
  const keys = keysOf(beat.target), shape = await regionShape(ctx, keys[0], beat);
  if (!shape) { console.warn(`depth_extrude: no shape for ${keys[0]}`); return null; }
  let inner = null;
  if (beat.inner !== false && shape.members) {
    const ms = await Promise.all(shape.members.map(k => regionShape(ctx, k, beat)));
    inner = ms.filter(Boolean).flatMap(m => m.polys.map(p => [p[0]]));
  }
  const L = mapLayer(ctx, beat.layer ?? 30);
  const Hpx = beat.height_px ?? (beat.height_pct ?? 19) / 100 * 1080, dur = beat.dur ?? 0.9, settle = beat.settle ?? 0.02;
  // the block's footprint = the region smoothed at the scale it is seen (no comb walls / stalactite base / rim scribbles)
  const bpolys = blockPolys(ctx, shape, beat.scale_t ?? beat.t + dur, { close_px: beat.close_px ?? 5, smooth_px: beat.smooth_px ?? 1.5,
    simplify_px: beat.simplify_px ?? 0.8, min_island_pct: beat.min_island_pct ?? 1.5, min_island_px: beat.min_island_px ?? 0 });
  let Dnow = 0;
  const id = beat.id || `extrude:${keys[0]}`;
  if (beat.sfx !== false) { ctx.sfx(beat.sfx || 'WHOOSH', beat.t - 0.1, beat.db ?? -10); ctx.sfx('THUD', beat.t + dur * 0.45, (beat.db ?? -10) - 2); }
  return {
    pre() { L.begin(); },
    late() {
      if (beat.outline_keep !== true && Dnow > 0) for (const k of keys) scaleRowAlpha(ctx, k, 2, 1 - Math.min(1, Dnow / 20));   // ROW.outline
      L.flush();
    },
    update(t) {
      const tau = t - beat.t; Dnow = 0;
      if (tau < 0) return;
      // height: rise to 1 + settle, then settle back over 0.2 s; retract at `until`
      let h = tau < dur ? eRise(tau / dur) * (1 + settle) : 1 + settle * (1 - ctx.util.eiosine(Math.min(1, (tau - dur) / 0.2)));
      if (beat.ease && beat.ease !== 'rise' && tau < dur) h = ctx.ease(beat.ease, tau / dur);
      let fillA = 1;
      if (beat.until != null && t > beat.until) {
        const u = (t - beat.until) / (beat.retract ?? 0.3);
        h *= 1 - ctx.util.ei3(Math.min(1, u));
        fillA = 1 - Math.max(0, Math.min(1, (t - beat.until - (beat.retract ?? 0.3)) / (beat.fill_out ?? 0.3)));
      }
      if (fillA <= 0) return;
      const top = roleColour(beat, ctx.map.uniforms.uSkin.value);
      for (const k of keys) {
        if (beat.flat_fill !== false) { ctx.map.setFill(k, top, (beat.fill_alpha ?? 1) * fillA); ctx.map.raw.setFlat(k, 1); }
        if (shape.members) ctx.map.raw.setBorderHide(k, 0);
      }
      const D = Hpx * h; Dnow = D;
      const sp = projectPolys(ctx, bpolys, 1.0, 0);
      const sb = screenBox(sp);
      publish(ctx, id, { top: { x: sb.cx, y: sb.cy - D }, right: { x: sb.x1, y: (sb.y0 + sb.y1) / 2 - D }, left: { x: sb.x0, y: (sb.y0 + sb.y1) / 2 - D },
        topEdge: { x: sb.cx, y: sb.y0 - D }, depth: D, t });
      if (D < 0.5) return;
      const ip = inner ? projectPolys(ctx, inner, 1.0, 700) : null;
      L.queue(sb.y1, g => drawBlock(g, sp, D, { top, wallTop: beat.wall || wallColour(top), wallBase: beat.wall_base || null,
        rimPx: beat.rim_px ?? 2.5, inner: ip, banding: beat.banding ?? 0, rimAlpha: Math.min(1, D / 10) }));
    },
    dispose() {},
  };
}
