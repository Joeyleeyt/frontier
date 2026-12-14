// progress — a ring that fills to a percentage with the number under it and an icon/image in the middle ("20%").
// beat: {t, device:'progress', at:[lon,lat] | x,y, value:20, r:80, color:'#ffffff', track:'rgba(255,255,255,0.25)',
//        width:10, fill:0.9 (s), label:true, size:46, image:'key' | icon:'tent', until, out}
export const z = 64;
export function create(b, ctx) {
  const fnt = ctx.fonts.heavy || { family: 'sans-serif', weight: '900' };
  const fa = b.icon ? ctx.tl.icons?.[b.icon] : null;
  const path = fa ? new Path2D(fa.d) : null, vb = fa ? fa.vb.split(/\s+/).map(Number) : null;
  const img = b.image ? ctx.images[b.image] : null;
  const fill = b.fill ?? 0.9, until = b.until ?? null, tout = b.out ?? 0.25;
  if (b.sfx !== false) ctx.sfx('ticks', b.t + 0.2, b.db ?? -18, { dur: fill });
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const out = until != null ? ctx.env(t, b.t, 0, until, tout) : 1;
      if (out <= 0.001) return;
      const [x, y] = b.at ? P(b.at[0], b.at[1]) : [b.x ?? 960, b.y ?? 540];
      const ms = b.at ? ctx.mapScale(b, P, 0.6, 1.6) : 1;
      const r = (b.r ?? 120) * ms;
      const trk = ctx.clamp((t - b.t) / 0.4);                        // the track draws on in 0.4 s
      const p = ctx.E.inOutQuad(ctx.clamp((t - b.t - 0.25) / (b.fill ?? 2.6))) * (b.value ?? 50) / 100;
      g.save(); g.globalAlpha = out; g.translate(x, y);
      g.lineWidth = b.width ?? Math.max(8, r * 0.1); g.lineCap = 'butt';
      g.strokeStyle = b.track || 'rgba(255,255,255,0.34)';
      g.beginPath(); g.arc(0, 0, r, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * trk); g.stroke();
      g.strokeStyle = b.color || '#fefefe';
      if (p > 0) { g.beginPath(); g.arc(0, 0, r, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * p); g.stroke(); }
      if (img) { const s = r * 1.1; g.drawImage(img, -s / 2, -s / 2, s, s * img.height / img.width); }
      else if (path) { const sc = r * 0.95 / Math.max(vb[2], vb[3]); g.save(); g.scale(sc, sc); g.translate(-vb[0] - vb[2] / 2, -vb[1] - vb[3] / 2); g.fillStyle = b.color || '#fff'; g.fill(path); g.restore(); }
      if (b.label !== false) {
        const size = (b.size ?? r * 0.58);
        g.font = ctx.D.font(fnt, size); g.textAlign = 'center'; g.textBaseline = 'middle';
        g.globalAlpha = out * (0.35 + 0.65 * ctx.clamp((t - b.t - 0.5) / 0.6));
        g.fillStyle = '#fefefe';
        g.fillText(`${Math.round(p * 100)}%`, 0, r * 1.54);
      }
      g.restore();
    },
  };
}
