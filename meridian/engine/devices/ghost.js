// ghost — "drop it onto Europe": a country's true-size outline lifts off and slides to another part of the world.
// Every vertex keeps its real distance from the anchor: north-south offsets in degrees of latitude unchanged, east-west
// offsets rescaled by cos(lat)/cos(new lat) — so on the Mercator map the shape grows towards the poles and shrinks
// towards the equator exactly as the real size demands.
// beat: {t, device:'ghost', target:'CHL', from:[lon,lat] (anchor in place), to:[lon,lat] (where the anchor lands),
//        dur:2.4, ease:'easy', color:'#e0281e', alpha:0.55, outline:'#ff4a3d', lift:0.035, until, out}
export const z = 68;
export function create(b, ctx) {
  const ids = Array.isArray(b.target) ? b.target : [b.target];
  const rings = [];
  for (const id of ids) { const f = ctx.feats[id]; if (f) rings.push(...f.rings); }
  if (!rings.length) return null;
  let a = b.from;
  if (!a) {                                            // default anchor: the top-centre of the shape
    let n = -90, sx = 0, k = 0;
    for (const r of rings) for (const p of r) { if (p[1] > n) n = p[1]; sx += p[0]; k++; }
    a = [sx / k, n];
  }
  const to = b.to, dur = b.dur ?? 2.4, until = b.until ?? null, tout = b.out ?? 0.35;
  const color = b.color || '#e0281e', ol = b.outline || '#ff4a3d';
  const cosd = (d) => Math.cos(d * Math.PI / 180);
  if (b.sfx !== false) { ctx.sfx('whoosh', b.t + 0.1, b.db ?? -11); ctx.sfx('pop', b.t + dur, (b.db ?? -11) - 2); }
  function moved(p) {                                   // anchor position along the trip (straight in lon/lat)
    return [a[0] + (to[0] - a[0]) * p, a[1] + (to[1] - a[1]) * p];
  }
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const out = until != null ? ctx.env(t, b.t, 0, until, tout) : 1;
      if (out <= 0.001) return;
      const k = ctx.clamp((t - b.t) / dur);
      const p = ctx.ease(b.ease || 'easy', k);
      const B = moved(p);
      const path = new Path2D();
      for (const r of rings) {
        r.forEach((q, i) => {
          const lat = B[1] + (q[1] - a[1]);
          const lon = B[0] + (q[0] - a[0]) * cosd(q[1]) / Math.max(0.05, cosd(lat));
          const [x, y] = P(lon, lat);
          if (i === 0) path.moveTo(x, y); else path.lineTo(x, y);
        });
        path.closePath();
      }
      // lifted while it travels: a soft shadow under it and a 3 % scale bump around the centre of the screen shape
      const lift = (b.lift ?? 0.035) * Math.sin(Math.PI * k);
      g.save();
      g.globalAlpha = out * ctx.clamp((t - b.t) / 0.2);
      if (lift > 0.001) {
        g.save();
        g.translate(10 * lift / 0.035, 16 * lift / 0.035);
        g.fillStyle = 'rgba(0,0,0,0.45)'; g.filter = 'blur(10px)'; g.fill(path); g.filter = 'none';
        g.restore();
      }
      g.fillStyle = ctx.D.hexA(color, b.alpha ?? 0.55);
      g.fill(path);
      ctx.D.glowStroke(g, path, { color: ol, width: b.width ?? 2.6, glow: [{ blur: 14, alpha: 0.85, width: 3.5 }] });
      g.restore();
    },
  };
}
