// measure — a height/length callout: a dashed yellow line drawn from one end to the other, with texts written along it.
// beat: {t, device:'measure', x, y0, y1 (screen) | from:[lon,lat], to:[lon,lat], color:'#fce703', width:15,
//        right:'11,401 FEET', left:'(3,475 METERS)', size:60, draw:1.8, until, out}
export const z = 78;
export function create(b, ctx) {
  const fnt = ctx.fonts.heavy || { family: 'sans-serif', weight: '900' };
  const draw = b.draw ?? 1.8, until = b.until ?? null, tout = b.out ?? 0.5;
  const color = b.color || '#fce703', width = b.width ?? 15, size = b.size ?? 60;
  if (b.sfx !== false) ctx.sfx('draw', b.t, b.db ?? -16, { dur: draw });
  function vtext(g, txt, x, y0, y1, t0, t) {
    const chars = [...txt.toUpperCase()];
    g.save(); g.translate(x, (y0 + y1) / 2); g.rotate(Math.PI / 2);
    g.font = ctx.D.font(fnt, size); g.textBaseline = 'middle';
    const ws = chars.map((c) => g.measureText(c).width);
    let xx = -ws.reduce((a, c) => a + c, 0) / 2;
    chars.forEach((c, i) => {
      const a = ctx.clamp((t - t0 - i * 0.03) / 0.8);
      if (a > 0) {
        g.globalAlpha = a; g.shadowColor = 'rgba(0,0,0,0.5)'; g.shadowBlur = 15; g.fillStyle = '#ffffff';
        g.fillText(c, xx, 0);
      }
      xx += ws[i];
    });
    g.restore();
  }
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const ex = until != null ? ctx.env(t, b.t, 0, until, tout, 'linear', 'linear') : 1;
      if (ex <= 0.001) return;
      let x0, y0, x1, y1;
      if (b.from && b.to) { [x0, y0] = P(b.from[0], b.from[1]); [x1, y1] = P(b.to[0], b.to[1]); }
      else { x0 = x1 = b.x ?? 1500; y0 = b.y0 ?? 254; y1 = b.y1 ?? 839; }
      const k = ctx.E.outCubic(ctx.clamp((t - b.t) / draw));
      g.save(); g.globalAlpha = ex;
      g.strokeStyle = color; g.lineWidth = width; g.lineCap = 'butt'; g.setLineDash([16, 18]);
      g.beginPath(); g.moveTo(x0, y0); g.lineTo(x0 + (x1 - x0) * k, y0 + (y1 - y0) * k); g.stroke();
      g.setLineDash([]);
      if (b.right) vtext(g, b.right, x0 + width / 2 + 15 + size * 0.5, y0, y1, b.t + 0.1, t);
      if (b.left) vtext(g, b.left, x0 - width / 2 - 15 - size * 0.5, y0, y1, b.t + 0.5, t);
      g.restore();
    },
  };
}
