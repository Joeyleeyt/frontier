// swarm — white flat pictograms (planes, ships) that fly in from the edges toward the subject and turn as they go
// (measured, seg0 B1.5: 6 planes 130-260 px, grey-to-white over ~18 frames, heading turning 25-40 deg/s, ~300-400 px of
// travel in 1.5 s, screen space).
// beat: {t, device:'swarm', icon:'plane', n:6, size:[130,260], color:'#ffffff', stagger:0.12, speed:240, until, out}
export const z = 75;
export function create(b, ctx) {
  const fa = ctx.tl.icons?.[b.icon || 'plane'];
  if (!fa) return null;
  const path = new Path2D(fa.d), vb = fa.vb.split(/\s+/).map(Number);
  const n = b.n ?? 6, rnd = ctx.rnd;
  const [smin, smax] = b.size ?? [130, 260];
  const cx = b.x ?? 960, cy = b.y ?? 540;
  const items = [];
  for (let i = 0; i < n; i++) {
    const side = i % 4, u = rnd();
    // start near an edge, heading roughly at the centre with an offset
    const sx = side === 0 ? -60 + u * 200 : side === 1 ? 1980 - u * 200 : 200 + u * 1520;
    const sy = side === 2 ? -60 + rnd() * 150 : side === 3 ? 1140 - rnd() * 150 : 150 + rnd() * 780;
    const head = Math.atan2(cy - sy, cx - sx) + (rnd() - 0.5) * 0.9;
    items.push({ sx, sy, head, turn: (rnd() < 0.5 ? -1 : 1) * (0.45 + rnd() * 0.25), size: smin + rnd() * (smax - smin), t0: b.t + i * (b.stagger ?? 0.12) });
  }
  if (b.sfx !== false) ctx.sfx('whoosh', b.t, b.db ?? -14);
  const until = b.until ?? null, tout = b.out ?? 0.4;
  return {
    draw(g, t) {
      if (t < b.t) return;
      const ex = until != null ? ctx.env(t, b.t, 0, until, tout) : 1;
      if (ex <= 0.001) return;
      for (const it of items) {
        const lt = t - it.t0;
        if (lt < 0) continue;
        const a = it.head + it.turn * lt;
        // distance travelled with an easing start: integrate a constant speed along a turning heading (closed form)
        const v = b.speed ?? 240, w = it.turn;
        const x = it.sx + (Math.abs(w) < 1e-6 ? Math.cos(it.head) * v * lt : v / w * (Math.sin(a) - Math.sin(it.head)));
        const y = it.sy + (Math.abs(w) < 1e-6 ? Math.sin(it.head) * v * lt : -v / w * (Math.cos(a) - Math.cos(it.head)));
        const k = ctx.clamp(lt / 0.6);
        const grey = Math.round(150 + 105 * k);
        g.save();
        g.globalAlpha = ex * ctx.clamp(lt / 0.15);
        g.translate(x, y); g.rotate(a + (b.icon_angle ?? 0) * Math.PI / 180);
        const s = it.size * (0.75 + 0.25 * ctx.E.outCubic(k)) / Math.max(vb[2], vb[3]);
        g.scale(s, s); g.translate(-vb[0] - vb[2] / 2, -vb[1] - vb[3] / 2);
        g.fillStyle = b.color || `rgb(${grey},${grey},${grey})`;
        g.fill(path);
        g.restore();
      }
    },
  };
}
