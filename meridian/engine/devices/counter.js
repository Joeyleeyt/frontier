// counter — a number that counts up to the spoken figure and lands on the word ("$5.3 MILLION", "8,200 SHIPS",
// "20%", "1999"), as bare chunky text, on a coloured box, or on a white box with a black border.
// beat: {t, device:'counter', at:[lon,lat] | x,y, from:0, to:8200, decimals:0, prefix:'$', suffix:' SHIPS',
//        count:0.9 (s), box:'none'|'color'|'caption', bg, fg, size:64, rot, in:0.25, until, out:0.2}
export const z = 66;
export function create(b, ctx) {
  const fnt = ctx.fonts[b.font || 'heavy'] || { family: 'sans-serif', weight: '900' };
  const size = b.size ?? 64, count = b.count ?? 0.9, tin = b.in ?? 0.25, tout = b.out ?? 0.2, until = b.until ?? null;
  const box = b.box || 'none';
  if (b.sfx !== false) { ctx.sfx('ticks', b.t, (b.db ?? -18), { dur: count }); ctx.sfx('pop', b.t + count, (b.db ?? -15)); }
  const fmt = (v) => {
    const d = b.decimals ?? 0;
    let s = v.toFixed(d);
    if (b.sep !== false) { const [i, f] = s.split('.'); s = i.replace(/\B(?=(\d{3})+(?!\d))/g, b.sep || ',') + (f ? '.' + f : ''); }
    return (b.prefix || '') + s + (b.suffix || '');
  };
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const out = until != null ? ctx.env(t, b.t, 0, until, tout) : 1;
      if (out <= 0.001) return;
      const k = ctx.clamp((t - b.t) / tin);
      const c = ctx.E.outCubic(ctx.clamp((t - b.t) / count));
      const v = (b.from ?? 0) + ((b.to ?? 0) - (b.from ?? 0)) * c;
      const text = (b.upper === false ? fmt(v) : fmt(v).toUpperCase());
      const [x, y] = b.at ? P(b.at[0], b.at[1]) : [b.x ?? 960, b.y ?? 540];
      g.save();
      g.translate(x + (b.dx || 0), y + (b.dy || 0)); if (b.rot) g.rotate(b.rot * Math.PI / 180);
      const s = (1 - Math.pow(0.8, Math.max(0, t - b.t) / 0.1 * 1.6));   // a tiny bump as it lands
      g.scale(s, s); g.globalAlpha = out * ctx.clamp(k * 3);
      g.font = ctx.D.font(fnt, size); ctx.D.setTracking(g, b.tracking ?? 0.5);
      g.textAlign = 'center'; g.textBaseline = 'middle';
      const full = fmt(b.to ?? 0).toUpperCase();
      const tw = g.measureText(full).width;
      if (box !== 'none') {
        const pw = tw + size * 0.5, ph = size * 1.12;
        g.fillStyle = box === 'caption' ? '#ffffff' : (b.bg || '#1fb83c');
        g.fillRect(-pw / 2, -ph / 2, pw, ph);
        if (box === 'caption') { g.strokeStyle = '#000'; g.lineWidth = Math.max(3, size * 0.07); g.strokeRect(-pw / 2, -ph / 2, pw, ph); }
      } else { g.shadowColor = 'rgba(0,0,0,0.6)'; g.shadowBlur = 12; g.shadowOffsetY = 3; }
      g.fillStyle = b.fg || (box === 'caption' ? '#000000' : '#ffffff');
      g.fillText(text, 0, size * 0.05);
      g.restore();
    },
  };
}
