// dim — darken the whole map (optionally keeping holes for targets) to focus the eye.
// beat: {t, device:'dim', amount:0.35, keep:['PAN'], in, until, out}
export const z = 15;
export function create(b, ctx) {
  const keep = [];
  for (const id of (b.keep || [])) { const f = ctx.feats[id]; if (f) keep.push(...f.rings); }
  return {
    draw(g, t, P) {
      const a = ctx.env(t, b.t, b.in ?? 0.5, b.until ?? null, b.out ?? 0.5) * (b.amount ?? 0.35);
      if (a <= 0.001) return;
      g.save();
      if (keep.length) {
        const { path } = ctx.D.ringsPath(P, keep, true);
        const outer = new Path2D(); outer.rect(-10, -10, 1940, 1100); outer.addPath(path);
        g.clip(outer, 'evenodd');
      }
      g.fillStyle = `rgba(0,0,0,${a})`; g.fillRect(0, 0, 1920, 1080);
      g.restore();
    },
  };
}
