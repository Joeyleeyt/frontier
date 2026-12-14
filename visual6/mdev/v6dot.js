// v6dot — a place dot in the map plane: pops in 3-4 f (y04 00:19.7), optional pulse ring (1.16 s period, y01 02:13.8).
// beat: {t, device:'v6dot', at:[lon,lat], color, r, ring:true, pulse:1.16, until, out}
export const z = 54;
export function create(b, ctx) {
  const color = b.color || '#ffffff', r = b.r ?? 8, until = b.until ?? null, tout = b.out ?? 0.3;
  if (b.sfx !== false) ctx.sfx(b.sfx || 'pop', b.t, b.db ?? -20);
  return {
    draw(g, t, P) {
      if (t < b.t || !b.at) return;
      const ex = until != null ? ctx.env(t, b.t, 0, until, tout) : 1;
      if (ex <= 0.001) return;
      const lt = t - b.t, k = ctx.E.outBack(ctx.clamp(lt / (b.pop ?? 0.12)), 2.2);
      const [x, y] = P(b.at[0], b.at[1]);
      g.save(); g.globalAlpha = ex;
      if (b.haze) {                                       // an additive soft haze (M3 "them", y12 00:00)
        const hr = (b.haze.r ?? 300) * ctx.clamp(lt / 0.8 + 0.2);
        const gr = g.createRadialGradient(x, y, 0, x, y, hr);
        gr.addColorStop(0, ctx.D.hexA(b.haze.color || '#CF849F', b.haze.alpha ?? 0.3));
        gr.addColorStop(1, ctx.D.hexA(b.haze.color || '#CF849F', 0));
        g.globalCompositeOperation = 'lighter'; g.fillStyle = gr; g.fillRect(x - hr, y - hr, hr * 2, hr * 2);
        g.globalCompositeOperation = 'source-over';
      }
      if (b.pulse) {
        const ph = (lt % b.pulse) / b.pulse;
        g.strokeStyle = color; g.lineWidth = 2; g.globalAlpha = ex * (1 - ph) * 0.8;
        g.beginPath(); g.arc(x, y, r + ph * r * 3.2, 0, Math.PI * 2); g.stroke();
        g.globalAlpha = ex;
      }
      g.fillStyle = color; g.shadowColor = 'rgba(0,0,0,0.45)'; g.shadowBlur = 6;
      g.beginPath(); g.arc(x, y, Math.max(0, r * k), 0, Math.PI * 2); g.fill();
      if (b.ring) { g.shadowBlur = 0; g.strokeStyle = color; g.lineWidth = 2; g.beginPath(); g.arc(x, y, r * k + 5, 0, Math.PI * 2); g.stroke(); }
      g.restore();
    },
  };
}
