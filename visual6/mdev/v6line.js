// v6line — routes of the v6 families (VISUAL_SYSTEMS §2.2 M3/M5, §2.4).
//   the line grows from its start (`draw` s, ease-out — network tendrils grow from the hub) with a core + glow;
//   packets: white dots every `every` px travelling to the tip (M3, y12 00:00: every 60-90 px);
//   beads: nodes every `every` px that pop as the head passes them (M5, y14 19:22: 60-115 px);
//   pulse: a travelling signal of `len` (0.15) of the route every `period` s (y04 01:46, 45 f).
// beat: {t, device:'v6line', path:[[lon,lat]...], color, width, glow, draw, ease, packets:{color,every,speed,size},
//        beads:{every,size,color}, pulse:{period,len,color}, alpha, until, out}
export const z = 42;
export function create(b, ctx) {
  if (!b.path || b.path.length < 2) return null;
  const color = b.color || '#ffffff', width = b.width ?? 3, draw = b.draw ?? 1.6;
  const until = b.until ?? null, tout = b.out ?? 0.4;
  if (b.sfx !== false) ctx.sfx(b.sfx || 'draw', b.t, b.db ?? -18, { dur: draw });
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const ex = until != null ? ctx.env(t, b.t, 0, until, tout) : 1;
      if (ex <= 0.001) return;
      const lt = t - b.t;
      const pl = ctx.D.polyline(P, b.path);
      const p = ctx.ease(b.ease || 'outCubic', lt / draw);
      const head = pl.len * p;
      const sub = ctx.D.subPath(pl, 0, head);
      const a = ex * (b.alpha ?? 1);
      ctx.D.glowStroke(g, sub, { color, width, alpha: a, cap: 'round',
        glow: [{ blur: b.glow ?? 10, alpha: 0.75, width: width + 4 }, { blur: (b.glow ?? 10) * 2.2, alpha: 0.35, width: width + 8 }] });
      const pk = b.packets;
      if (pk && head > 4) {
        const every = pk.every ?? 75, speed = pk.speed ?? 120, sz = pk.size ?? 2.6;
        g.save(); g.fillStyle = pk.color || '#ffffff'; g.shadowColor = pk.color || '#ffffff'; g.shadowBlur = 8; g.globalAlpha = a;
        const off = (lt * speed) % every;
        for (let s = off; s < head; s += every) {
          const q = ctx.D.along(pl, s);
          const fade = Math.min(1, (head - s) / 30);
          g.globalAlpha = a * fade;
          g.beginPath(); g.arc(q.x, q.y, sz, 0, Math.PI * 2); g.fill();
        }
        g.restore();
      }
      const bd = b.beads;
      if (bd) {
        const every = bd.every ?? 90, r = bd.size ?? 4.5;
        g.save(); g.fillStyle = bd.color || color; g.shadowColor = bd.color || color; g.shadowBlur = 10;
        for (let s = every * 0.5; s < pl.len; s += every) {
          if (s > head) break;
          const k = ctx.clamp((head - s) / 18);
          const q = ctx.D.along(pl, s);
          g.globalAlpha = a * k;
          g.beginPath(); g.arc(q.x, q.y, r * (0.6 + 0.4 * ctx.E.outBack(k)), 0, Math.PI * 2); g.fill();
        }
        g.restore();
      }
      const pu = b.pulse;
      if (pu && p >= 0.999) {
        const per = pu.period ?? 1.5, k = ((lt - draw) % per) / per;
        const L = pl.len * (pu.len ?? 0.15), h2 = (pl.len + L) * k;
        const cs = ctx.D.subPath(pl, Math.max(0, h2 - L), Math.min(pl.len, h2));
        ctx.D.glowStroke(g, cs, { color: pu.color || '#F9FF05', width: width + 1, alpha: a, cap: 'round',
          glow: [{ blur: 12, alpha: 0.8, width: width + 4 }] });
      }
    },
  };
}
