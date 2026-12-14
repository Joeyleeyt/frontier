// xout — a hand-drawn-fast red X over something (a sticker, a banknote, a place): two strokes that slash on.
// beat: {t, device:'xout', at:[lon,lat] | x,y, w:220, h:160, color:'#ff2020', width:12, dur:0.3, until, out}
export const z = 80;
export function create(b, ctx) {
  const dur = b.dur ?? 1.5, until = b.until ?? null, tout = b.out ?? 1.07;
  if (b.sfx !== false) { ctx.sfx(b.sfx || 'slash', b.t, b.db ?? -12); ctx.sfx(b.sfx || 'slash', b.t + dur / 2, b.db ?? -12); }
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const out = until != null ? ctx.env(t, b.t, 0, until, tout, 'linear', 'linear') : 1;
      if (out <= 0.001) return;
      const [x, y] = b.at ? P(b.at[0], b.at[1]) : [b.x ?? 960, b.y ?? 540];
      const w = b.w ?? 220, h = b.h ?? 160;
      // both strokes at once from their tails: linear, then an ease-out landing (~1.5 s)
      const u = ctx.clamp((t - b.t) / (b.dur ?? 1.5));
      const k = u < 0.5 ? u * 1.4 : 0.7 + 0.3 * ctx.E.outCubic((u - 0.5) / 0.5);
      g.save(); g.globalAlpha = out; g.translate(x + (b.dx || 0), y + (b.dy || 0));
      g.strokeStyle = b.color || '#fc0004'; g.lineWidth = b.width ?? 10; g.lineCap = 'butt';
      g.shadowColor = 'rgba(252,0,4,0.75)'; g.shadowBlur = 14;
      g.beginPath(); g.moveTo(-w / 2, -h / 2); g.lineTo(-w / 2 + w * k, -h / 2 + h * k); g.stroke();
      g.beginPath(); g.moveTo(-w / 2, h / 2); g.lineTo(-w / 2 + w * k, h / 2 - h * k); g.stroke();
      g.restore();
    },
  };
}
