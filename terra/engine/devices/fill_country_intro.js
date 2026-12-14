// #24 fill_country_intro — the country introduction (ref 8.6-10.2 Bolivia): a dark translucent RIPPLE ring from the
// point (6 px, r 0 -> ~25 %W in 0.6 s, fading), the YELLOW OUTLINE #FFD940 (5-6 px core #FFD93D + 15 px soft glow)
// traced CLOCKWISE on screen from the region's 9 o'clock (westmost) point as a trim path in 0.4 s linear, DARKEN
// (sat x.25, lum x.81) fading in over 0.6 s, then the outline fades leaving the darken. The flag chip + name type-on are
// camtext's #74 (fire them at t+0.1 / t+0.2). Timing (rel. to t): ripple 0-0.6, trace 0.2-0.6, darken 0.4-1.0, outline
// out 1.2-1.4.
// beat: {t, target, at:{lon,lat} (ripple centre; default the centroid), ripple:true, ripple_px:6, ripple_r_pct:25,
//        trace_t:0.2, trace_dur:0.4, color:'#ffd93d', width_px:5.5, glow_px:15, start:'west'|'north'|'east'|'south',
//        darken:true | false | {sat:.25, lum:.81, t:0.4, dur:0.6}, outline_out:[1.2, 1.4] | null (keep),
//        hide_borders:false, islands:false (also trace islands > 2 % of the main ring), until:null, out:0.4,
//        layer:45, sfx:false (silent: the chip/label carry the DING)}
import { keysOf, regionShape, mainRing, ringArea, shapeCentroid, mapLayer, projectLine, measure, slice, strokePts, wToScreen, llAt, rgba } from './_mapdepth.js';

export async function create(beat, ctx) {
  const keys = keysOf(beat.target), shape = await regionShape(ctx, keys[0], beat);
  if (!shape) console.warn(`fill_country_intro: no shape for ${keys[0]}`);
  const L = mapLayer(ctx, beat.layer ?? 45);
  const at = llAt(ctx, beat.at);
  const cW = at ? (p => [p.x, p.y])(ctx.ll2w(at.lon, at.lat)) : (shape ? shapeCentroid(shape) : null);
  const rings = [];
  if (shape) {
    const main = mainRing(shape), A = Math.abs(ringArea(main));
    rings.push(main);
    if (beat.islands) for (const poly of shape.polys) if (poly[0] !== main && Math.abs(ringArea(poly[0])) > 0.02 * A) rings.push(poly[0]);
  }
  const trT = beat.trace_t ?? 0.2, trD = beat.trace_dur ?? 0.4, col = beat.color || '#ffd93d';
  const dk = beat.darken === false ? null : Object.assign({ sat: 0.25, lum: 0.81, t: 0.4, dur: 0.6 }, typeof beat.darken === 'object' ? beat.darken : {});
  const oo = beat.outline_out === null ? null : (beat.outline_out || [1.2, 1.4]);
  if (beat.sfx) ctx.sfx(beat.sfx, beat.t + 0.1, beat.db ?? -14);
  // screen ring: start at the requested side, clockwise on screen (y down)
  function ordered(pts) {
    let a = 0; for (let i = 0, n = pts.length; i < n; i++) { const p = pts[i], q = pts[(i + 1) % n]; a += p[0] * q[1] - q[0] * p[1]; }
    const r = a < 0 ? pts.slice().reverse() : pts.slice();      // screen y down: positive area = clockwise
    const side = beat.start || 'west';
    let k = 0, best = Infinity;
    r.forEach((p, i) => { const v = side === 'west' ? p[0] : side === 'east' ? -p[0] : side === 'north' ? p[1] : -p[1]; if (v < best) { best = v; k = i; } });
    const o = r.slice(k).concat(r.slice(0, k)); o.push(o[0]);
    return o;
  }
  return {
    pre() { L.begin(); },
    update(t) {
      const tau = t - beat.t;
      if (tau < 0) return;
      let fade = 1;
      if (beat.until != null) fade = 1 - Math.max(0, Math.min(1, (t - beat.until) / (beat.out ?? 0.4)));
      if (fade <= 0) return;
      if (dk) {
        const p = ctx.util.eo3(Math.max(0, Math.min(1, (tau - dk.t) / dk.dur))) * fade;
        if (p > 0) for (const k of keys) ctx.map.setDarken(k, dk.sat, dk.lum, p);
      }
      if (beat.hide_borders) for (const k of keys) ctx.map.raw.setBorderHide(k, fade);
      const g = L.use();
      // ripple ring
      if (beat.ripple !== false && cW && tau < 0.65) {
        const c = wToScreen(ctx, cW[0], cW[1]), p = Math.min(1, tau / 0.6);
        const r = ctx.util.eo3(p) * (beat.ripple_r_pct ?? 25) / 100 * 1920;
        g.save(); g.lineWidth = beat.ripple_px ?? 10; g.strokeStyle = `rgba(28,30,34,${(0.4 * (1 - p) * fade).toFixed(3)})`;
        g.filter = 'blur(1.5px)'; g.beginPath(); g.arc(c.x, c.y, Math.max(1, r), 0, Math.PI * 2); g.stroke(); g.restore();
      }
      // traced outline
      let oa = fade;
      if (oo) oa *= 1 - Math.max(0, Math.min(1, (tau - oo[0]) / (oo[1] - oo[0])));
      const tp = Math.max(0, Math.min(1, (tau - trT) / trD));
      if (tp > 0 && oa > 0) {
        g.save(); g.lineJoin = 'round'; g.lineCap = 'round';
        for (const ring of rings) {
          const m = measure(ordered(projectLine(ctx, ring, 1.2)));
          const pts = tp >= 1 ? m.pts : slice(m, 0, m.len * tp);
          // outer + inner glow lifting the neighbours, then the core
          g.shadowColor = rgba(col, 0.9 * oa); g.shadowBlur = beat.glow_px ?? 15;
          g.strokeStyle = rgba(col, 0.55 * oa); g.lineWidth = (beat.width_px ?? 5.5) + 4; strokePts(g, pts); g.stroke();
          g.shadowBlur = 0; g.strokeStyle = rgba(col, oa); g.lineWidth = beat.width_px ?? 5.5; strokePts(g, pts); g.stroke();
          g.strokeStyle = `rgba(255,250,215,${(0.55 * oa).toFixed(3)})`; g.lineWidth = 1.4; strokePts(g, pts); g.stroke();
        }
        g.restore();
      }
    },
    dispose() {},
  };
}
