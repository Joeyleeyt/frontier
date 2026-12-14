// caption — the black-on-white bottom caption ("NO INDEPENDENCE FOR YOU!"), measured on seg0 B1.3:
//   sharp-cornered white box, 17 px padding, black Montserrat-Black-like caps (cap 72 px = font ~100 px), centred,
//   bottom at y 939 (141 px above the frame edge); typewriter-pop: glyph k starts ~1.3 frames after k-1 at first and
//   ~4 frames apart at the end (ease-out typing over ~1.5 s), each glyph scales 0.17 -> 1.11 -> 1.0 (12 + 17 frames),
//   the box's right edge follows the typing; its top edge overshoots 7 px; hold; exit = linear fade ~1.47 s.
// beat: {t, device:'caption', text, size:100, y:886 (centre), x:960, type:1.5, until, out:1.47}
export const z = 85;
export function create(b, ctx) {
  if (b.lines && b.lines.length > 1 && !b._line) {
    // stacked lines: each its own caption, the later ones inverted and typed after the first, bottoms aligned
    const n = b.lines.length, kids = [];
    b.lines.forEach((ln, i) => {
      const txt = typeof ln === 'string' ? ln : ln.text;
      const inv = typeof ln === 'string' ? i > 0 : !!ln.invert;
      kids.push(create({ ...b, _line: true, lines: null, text: txt, t: b.t + i * (b.line_gap ?? 0.8), size: b.size ?? 92,
                         y: (b.y ?? 935) - (n - 1 - i) * ((b.size ?? 92) * 0.72 + 30), invert: inv, sfx: i === 0 ? b.sfx : false }, ctx));
    });
    return { draw(g, t, P) { for (const k of kids) if (k) { g.save(); k.draw(g, t, P); g.restore(); } } };
  }
  const fnt = ctx.fonts.heavy || { family: 'sans-serif', weight: '900' };
  const text = b.upper === false ? String(b.text || '') : String(b.text || '').toUpperCase();
  const chars = [...text];
  const n = chars.length;
  let size = b.size ?? 100;
  const typeDur = b.type ?? Math.min(1.6, 0.25 + n * 0.05);
  const until = b.until ?? null, tout = b.out ?? 1.47;
  // glyph start times: ease-out over typeDur
  const starts = chars.map((_, i) => b.t + typeDur * (1 - Math.pow(1 - i / Math.max(1, n), 1.8)) * 0.93);
  if (b.sfx !== false) { for (let i = 0; i < n; i += 3) ctx.sfx('type', starts[i], (b.db ?? -18) - (i % 2)); }
  return {
    draw(g, t) {
      if (t < b.t) return;
      const ex = until != null ? ctx.env(t, b.t, 0, until, tout, 'linear', 'linear') : 1;
      if (ex <= 0.001) return;
      g.save();
      g.font = ctx.D.font(fnt, size); ctx.D.setTracking(g, 0);
      const ws = chars.map((c) => g.measureText(c).width);
      let tw = ws.reduce((a, c) => a + c, 0);
      if (tw > 1840) { size *= 1840 / tw; g.font = ctx.D.font(fnt, size); for (let i = 0; i < n; i++) ws[i] = g.measureText(chars[i]).width; tw = ws.reduce((a, c) => a + c, 0); }
      const pad = b.align === 'left' ? 13 : 17, cap = size * 0.72, bh = cap + pad * 2 + size * 0.06;
      const cx = b.x ?? 960, cy = b.y ?? 886;
      const x0 = b.align === 'left' ? (b.x ?? 277) + pad : cx - tw / 2;
      // the box grows with the typing front (its right edge = the last started glyph's right side)
      let front = 0, last = -1;
      for (let i = 0; i < n; i++) if (t >= starts[i]) { last = i; }
      for (let i = 0; i <= last; i++) front += ws[i];
      const lastK = last >= 0 ? ctx.clamp((t - starts[last]) / 0.4) : 0;
      const right = x0 + front - (last >= 0 ? ws[last] * (1 - ctx.E.outCubic(lastK)) : 0);
      const lead = ctx.clamp((t - b.t) / 0.43);
      const topOver = 7 * Math.sin(Math.PI * ctx.clamp(lead)) * (1 - lead * 0.6);
      const by = cy - bh / 2 - topOver;
      g.globalAlpha = ex;
      g.fillStyle = b.invert ? '#000000' : '#ffffff';
      g.fillRect(x0 - pad, by, Math.max(120, right - x0 + pad * 2), bh + topOver);
      g.fillStyle = b.invert ? '#ffffff' : '#000000'; g.textBaseline = 'alphabetic'; g.textAlign = 'center';
      let x = x0;
      for (let i = 0; i < n; i++) {
        const k = (t - starts[i]) / (29 / 30);
        if (k > 0 && chars[i] !== ' ') {
          // 0.17 -> 1.11 in 12 frames, settle to 1.0 over 17 more
          const u = k * 29 / 12;
          const s = u < 1 ? 0.17 + (1.11 - 0.17) * ctx.E.outCubic(u) : 1.11 - 0.11 * ctx.E.inOutQuad(Math.min(1, (u - 1) * 12 / 17));
          g.save();
          g.translate(x + ws[i] / 2, cy + cap / 2);
          g.scale(s, s);
          g.fillText(chars[i], 0, 0);
          g.restore();
        }
        x += ws[i];
      }
      g.restore();
    },
  };
}
