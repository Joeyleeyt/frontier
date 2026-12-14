// #37 line_drawn_border — a border drawn by a tool (ref 518.2-520.4 pencil hand, 505.2-508.4 magnifier; sample 14.05-
// 15.10 "drew a line straight across it"): a red line (#E5322B, 5-7 px, round caps, slight wobble, soft dark shadow)
// draws along the path while a TOOL STICKER (hand_pencil) rides the tip with a +-2 px writing jitter; on exit the line
// LIFTS (its shadow separates ~15 px = floats in 3D) then fades. The camera follow is the camera track's job.
// beat: {t, path:'parallel:38' | {parallel, from, to} | [[lon,lat],..] | {border:[A,B]} | {outline:K}, dur:1.05,
//        ease:'linear', color:'#e5322b', width_px:6, wobble_px:1.2, shadow:true,
//        tool:'hand_pencil' | <icon slug / png path> | null, tool_px:150, tool_tip:[0.175, 0.845] (tip in the sprite),
//        tool_in:'pop' | 'none' (none = handed over by an arc), tool_out:0.15 (s after the end: lift off + fade 0.3 s),
//        until:null (lift + fade start), lift_dur:0.35, out:0.3, layer:42, sfx:'PENCIL' | false, db:-16}
import { mapLayer, resolvePath, resample, projectLine, measure, slice, at, strokePts, iconImage, drawSticker, unitsPerPx, rgba } from './_mapdepth.js';

export async function create(beat, ctx) {
  const L = mapLayer(ctx, beat.layer ?? 42);
  let pts = await resolvePath(ctx, beat.path || 'parallel:38', beat);
  if (pts.length < 2) { console.warn('line_drawn_border: empty path'); return null; }
  const upp = unitsPerPx(ctx, beat.t);
  pts = resample(pts, 8 * upp);
  // map-anchored wobble: perpendicular offsets from a seeded smooth noise (wavelength ~70 px)
  const amp = (beat.wobble_px ?? 1.2) * upp, ph = ctx.rnd() * 100, ph2 = ctx.rnd() * 100;
  const wob = pts.map((p, i) => {
    const a = pts[Math.max(0, i - 1)], b = pts[Math.min(pts.length - 1, i + 1)], dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1;
    const n = Math.sin(i * 0.9 + ph) * 0.6 + Math.sin(i * 0.37 + ph2) * 0.4;
    return [p[0] - dy / l * n * amp, p[1] + dx / l * n * amp];
  });
  const img = beat.tool === null ? null : await iconImage(ctx, beat.tool || 'hand_pencil');
  const tip = beat.tool_tip || [0.175, 0.845], toolPx = beat.tool_px ?? 150;
  const dur = beat.dur ?? 1.05, col = beat.color || '#e5322b', w = beat.width_px ?? 6;
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'PENCIL', beat.t, beat.db ?? -16);
  return {
    pre() { L.begin(); },
    update(t) {
      const tau = t - beat.t;
      if (tau < 0) return;
      let lift = 0, fade = 1;
      if (beat.until != null && t > beat.until) {
        const u = t - beat.until, ld = beat.lift_dur ?? 0.35;
        lift = ctx.util.eo3(Math.min(1, u / ld));
        fade = 1 - Math.max(0, Math.min(1, (u - ld * 0.5) / (beat.out ?? 0.3)));
      }
      if (fade <= 0) return;
      const p = ctx.ease(beat.ease || 'linear', Math.min(1, tau / dur));
      const m = measure(projectLine(ctx, wob, 0.5));
      const s = m.len * p, line = slice(m, 0, s), g = L.use();
      g.save(); g.lineCap = 'round'; g.lineJoin = 'round';
      if (beat.shadow !== false && line.length > 1) {      // soft dark shadow; separates when the line lifts
        const ox = 2 + lift * 9, oy = 3 + lift * 12;
        g.save(); g.translate(ox, oy); g.filter = `blur(${(2.5 + lift * 3).toFixed(1)}px)`;
        g.strokeStyle = `rgba(20,10,5,${(0.38 * fade * (1 - lift * 0.35)).toFixed(3)})`; g.lineWidth = w + 1;
        strokePts(g, line); g.stroke(); g.restore();
      }
      if (line.length > 1) {
        g.translate(0, -lift * 4);
        g.strokeStyle = rgba(col, fade); g.lineWidth = w; strokePts(g, line); g.stroke();
        g.strokeStyle = `rgba(255,120,100,${(0.35 * fade).toFixed(3)})`; g.lineWidth = Math.max(1, w * 0.25);
        g.translate(-0.6, -0.8); strokePts(g, line); g.stroke();        // faint highlight on the top-left edge
      }
      g.restore();
      // the tool rides the tip
      if (img) {
        const tOut = dur + (beat.tool_out ?? 0.15);
        const pin = beat.tool_in === 'none' ? 1 : ctx.util.epop(Math.min(1, tau / 0.18), 0.08);
        const pout = Math.max(0, Math.min(1, (tau - tOut) / 0.3));
        if (pout < 1) {
          const h = at(m, s), jit = tau < dur ? Math.sin(tau * 2 * Math.PI * 7.5) * 2 : 0, jit2 = tau < dur ? Math.cos(tau * 2 * Math.PI * 5.3) * 1.5 : 0;
          drawSticker(g, img, h.x + jit + pout * 50, h.y + jit2 - pout * 70, toolPx, { anchor: tip, alpha: (1 - pout) * fade, sx: pin, sy: pin, lift: 10 + pout * 30 });
        }
      }
    },
    dispose() {},
  };
}
