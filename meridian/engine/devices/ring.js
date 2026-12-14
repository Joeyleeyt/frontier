// ring — a locator circle around a small place (world view), optional pulse; neon ring with glow (DARIEN GAP).
// beat: {t, device:'ring', at:[lon,lat], r:60 (px) | km, color:'#ff2a2a', width:6, fill:0.18, glow:18, pulse:true,
//        anim:'grow'|'draw', in:0.45, until, out:0.3}
export const z = 58;
export function create(b, ctx) {
  const color = b.color || '#ff2a2a';
  const tin = b.in ?? 0.45, tout = b.out ?? 0.3, until = b.until ?? null;
  if (b.sfx !== false) ctx.sfx(b.sfx || 'ring', b.t, b.db ?? -15);
  if (b.mode === 'ping' || b.anim === 'ping') {
    const color2 = b.color || '#ff0000', period = b.period ?? 2.07, until2 = b.until ?? null;
    if (b.sfx !== false) for (let k = 0; k < 4; k++) ctx.sfx('ring', b.t + k * period, (b.db ?? -18) - k * 2);
    return {
      draw(g, t, P) {
        if (t < b.t || (until2 != null && t > until2)) return;
        const [x, y] = P(b.at[0], b.at[1]);
        const r0 = b.r0 ?? 22, r1 = b.r ?? 84;
        const lt = (t - b.t) % period;
        g.save();
        const fadeIn = ctx.clamp(lt / (8 / 30));
        if (lt < 0.27) {                                  // the disc
          g.globalAlpha = 0.6 * fadeIn; g.fillStyle = color2;
          g.beginPath(); g.arc(x, y, r0, 0, Math.PI * 2); g.fill();
        } else {
          const u = ctx.clamp((lt - 0.27) / 1.6);
          const ro = r0 + (r1 - r0) * ctx.E.outCubic(u);
          const th = 10 - 7 * u;
          const a = 0.6 * (u < 0.35 ? 1 : 1 - ctx.E.inQuad((u - 0.35) / 0.65));
          g.globalAlpha = a; g.strokeStyle = color2; g.lineWidth = th;
          g.beginPath(); g.arc(x, y, Math.max(1, ro - th / 2), 0, Math.PI * 2); g.stroke();
        }
        g.restore();
      },
    };
  }
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const k = ctx.clamp((t - b.t) / tin);
      const out = until != null ? ctx.env(t, b.t, 0, until, tout) : 1;
      if (out <= 0.001) return;
      const [x, y] = P(b.at[0], b.at[1]);
      let r = b.r ?? 60;
      if (b.km) r = b.km * P.pxPerKm(b.at[1]);
      const anim = b.anim || 'grow';
      const rr = anim === 'grow' ? r * ctx.E.outBack(k, 1.6) : r;
      g.save();
      g.globalAlpha = out;
      if ((b.fill ?? 0.18) > 0) {
        const gr = g.createRadialGradient(x, y, 0, x, y, rr);
        gr.addColorStop(0, ctx.D.hexA(color, (b.fill ?? 0.18) * 1.2)); gr.addColorStop(1, ctx.D.hexA(color, (b.fill ?? 0.18) * 0.4));
        g.fillStyle = gr; g.beginPath(); g.arc(x, y, Math.max(0, rr), 0, Math.PI * 2); g.fill();
      }
      const path = new Path2D();
      const a0 = -Math.PI / 2, a1 = anim === 'draw' ? a0 + Math.PI * 2 * ctx.E.easy(k) : a0 + Math.PI * 2;
      path.arc(x, y, Math.max(0, rr), a0, a1);
      ctx.D.glowStroke(g, path, { color, width: b.width ?? 6, glow: [{ blur: b.glow ?? 18, alpha: 0.9, width: (b.width ?? 6) + 2 }] });
      if (b.pulse) {                                          // an expanding echo every 1.2 s while held
        const ph = ((t - b.t) % 1.2) / 1.2;
        g.globalAlpha = out * (1 - ph) * 0.6;
        g.strokeStyle = color; g.lineWidth = 3;
        g.beginPath(); g.arc(x, y, rr * (1 + ph * 0.6), 0, Math.PI * 2); g.stroke();
      }
      g.restore();
    },
  };
}
