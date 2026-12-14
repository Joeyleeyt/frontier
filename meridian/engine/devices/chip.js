// chip — a word on a coloured rounded box (COLOMBIA on green), or a small white pin chip with a pointer (BARU VOLCANO),
// or the black-bordered white caption box (NO INDEPENDENCE FOR YOU!).
// beat: {t, device:'chip', text, at:[lon,lat] | x,y (screen), kind:'box'|'pin'|'caption', bg:'#2bd14b', fg:'#fff',
//        border:{color,width}, size:30, pad:[14,8], radius:6, anchor:'center'|'above', rot:0, in:0.3, until, out:0.2}
export const z = 60;
export function create(b, ctx) {
  const kind = b.kind || 'box';
  const text = b.upper === false ? b.text : String(b.text || '').toUpperCase();
  const fnt = ctx.fonts[b.font || 'heavy'] || { family: 'sans-serif', weight: '900' };
  const size = b.size ?? (kind === 'pin' ? 36 : kind === 'caption' ? 40 : 30);
  const bg = b.bg ?? (kind === 'pin' ? '#ffffff' : kind === 'caption' ? '#ffffff' : '#25c94a');
  const fg = b.fg ?? (kind === 'pin' ? '#0c2110' : kind === 'caption' ? '#000000' : '#ffffff');
  // seg0 B2.6: COLOMBIA #03C22B / COSTA RICA #0B2899 boxes, sharp corners, white heavy caps, no shadow, no border
  const border = b.border ?? null;
  const pad = b.pad ?? (kind === 'pin' ? [16, 18] : kind === 'caption' ? [14, 6] : [15, 9]);
  const pinFnt = fnt;
  const radius = b.radius ?? (kind === 'pin' ? 2 : 0);
  const tin = b.in ?? 0.3, tout = b.out ?? 1.0, until = b.until ?? null;
  const typeDur = b.type ?? (kind === 'box' ? Math.min(1.2, 0.08 + [...(b.text || '')].length * 0.075) : 0);
  if (b.sfx !== false) ctx.sfx(b.sfx || 'pop', b.t, b.db ?? -15);
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const k = ctx.clamp((t - b.t) / tin);
      const out = until != null ? ctx.env(t, b.t, 0, until, tout, 'linear', 'linear') : 1;
      if (out <= 0.001) return;
      const ms = b.at && kind !== 'pin' ? ctx.mapScale(b, P, 0.6, 1.8) : 1;
      const s = (typeDur > 0 || b.anim === 'wipe' ? 1 : 1 - Math.pow(0.8, Math.max(0, t - b.t) / 0.1 * 1.6)) * ms;
      const [x, y] = b.at ? P(b.at[0], b.at[1]) : [b.x ?? 960, b.y ?? 900];
      g.save();
      g.font = ctx.D.font(kind === 'pin' ? pinFnt : fnt, size * (kind === 'pin' ? 0.72 : 1));
      ctx.D.setTracking(g, b.tracking ?? 0.5);
      const tw = g.measureText(text).width;
      const bw = tw + pad[0] * 2, bh = size * 0.98 + pad[1] * 2;
      let ox = -bw / 2, oy = -bh / 2;
      if (kind === 'pin') oy = -bh - 25;                       // the 27 x 25 tail's tip sits on the place
      g.translate(x + (b.dx || 0), y + (b.dy || 0));
      if (kind === 'pin') {                                   // opens horizontally from its centre in 3 frames
        const o = ctx.clamp((t - b.t) / (5 / 30));
        g.scale(0.32 + 0.68 * o, 1);
      }
      g.rotate(((b.rot || 0) + (b.at && kind !== 'pin' ? P.s.rot : 0)) * Math.PI / 180);
      g.scale(s, s);
      g.globalAlpha = out * ctx.clamp(k * 4);
      // typewriter-pop: the box grows with the typed letters (the right edge follows the newest glyph)
      let shown = text;
      if (typeDur > 0) {
        const nT = [...text].length, kk = ctx.clamp((t - b.t) / typeDur);
        const m = Math.max(1, Math.ceil(nT * (1 - Math.pow(1 - kk, 1.6))));
        shown = [...text].slice(0, m).join('');
        const sw = g.measureText(shown).width;
        g.beginPath(); g.rect(ox - 2, oy - 12, sw + pad[0] * 2 + 4, bh + 24); g.clip();
      }
      if (b.anim === 'wipe') { g.beginPath(); g.rect(ox - 4, oy - 4, (bw + 8) * ctx.E.outCubic(k), bh + 8); g.clip(); }
      if (b.shadow === true) { g.shadowColor = 'rgba(0,0,0,0.45)'; g.shadowBlur = 8; g.shadowOffsetY = 2; }
      g.fillStyle = bg;
      ctx.D.rrect(g, ox, oy, bw, bh, radius); g.fill();
      if (kind === 'pin') {                                   // the tail: 27 px wide, 25 px tall
        g.beginPath(); g.moveTo(-13.5, oy + bh - 0.5); g.lineTo(13.5, oy + bh - 0.5); g.lineTo(0, oy + bh + 25); g.closePath(); g.fill();
      }
      g.shadowColor = 'transparent';
      if (border && border.width > 0) { g.lineWidth = border.width; g.strokeStyle = border.color; ctx.D.rrect(g, ox, oy, bw, bh, radius); g.stroke(); }
      g.fillStyle = fg; g.textAlign = 'left'; g.textBaseline = 'middle';
      if (typeDur > 0) {                                    // each new glyph pops 0.4 -> 1.1 -> 1
        const chars = [...shown]; let xx = ox + pad[0];
        chars.forEach((c, i) => {
          const cw = g.measureText(c).width;
          const tStart = b.t + typeDur * (1 - Math.pow(1 - i / Math.max(1, [...text].length), 1 / 1.6));
          const u = ctx.clamp((t - tStart) / 0.3);
          const sc = u < 0.6 ? 0.4 + 0.7 * ctx.E.outCubic(u / 0.6) : 1.1 - 0.1 * ctx.E.inOutQuad((u - 0.6) / 0.4);
          g.save(); g.translate(xx + cw / 2, oy + bh / 2 + size * 0.06); g.scale(sc, sc); g.textAlign = 'center'; g.fillText(c, 0, 0); g.restore();
          xx += cw;
        });
      } else {
        g.textAlign = 'center';
        g.fillText(text, ox + bw / 2, oy + bh / 2 + size * 0.06);
      }
      g.restore();
    },
  };
}
