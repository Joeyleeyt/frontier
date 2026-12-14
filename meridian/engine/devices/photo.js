// photo — a real photograph on the map: white-bordered card (optionally tilted, polaroid) or a neon-framed inset,
// with an optional leader line to the place it shows and a caption box under it.
// beat: {t, device:'photo', image:'key', x,y (centre, screen) | at:[lon,lat] (+ dx,dy), w:520, h:340,
//        frame:{color:'#ffffff', width:10, radius:0}, rot:0, anim:'pop'|'slide-left'|'slide-right'|'drop'|'zoom',
//        leader:{to:[lon,lat], color:'#ffffff', width:3, dot:6}, caption:{text, size}, kenburns:0.04, in:0.4, until, out:0.3}
export const z = 72;
export function create(b, ctx) {
  const img = ctx.images[b.image];
  if (!img) { console.warn('photo: no image', b.image); return null; }
  let w = b.w ?? 520, h = b.h ?? Math.round((b.w ?? 520) * img.height / img.width);
  if (b.kind === 'inset') {                              // seg1: photo cards ~93 % of the frame height, from the centre
    h = b.h ?? 980; w = Math.min(1800, Math.round(h * Math.min(1.78, img.width / img.height)));
  }
  const fr = { color: '#ffffff', width: b.kind === 'inset' ? 8 : 6, radius: 0, ...(b.frame || {}) };     // measured: 6-8 px border, no shadow
  const tin = b.in ?? 0.4, tout = b.out ?? 0.3, until = b.until ?? null;
  const fnt = ctx.fonts.heavy || { family: 'sans-serif', weight: '900' };
  if (b.sfx !== false) ctx.sfx(b.sfx || (b.anim && b.anim.startsWith('slide') ? 'whoosh' : 'pop'), b.t, b.db ?? -14);
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const k = ctx.clamp((t - b.t) / tin);
      const out = until != null ? (b.anim === 'unfold' || !b.anim || b.anim === 'pop' ? (t < until ? 1 : 0) : ctx.env(t, b.t, 0, until, tout)) : 1;
      if (out <= 0.001) return;
      let [x, y] = b.at ? P(b.at[0], b.at[1]) : (b.kind === 'inset' ? [960, 540] : [b.x ?? 1300, b.y ?? 420]);
      x += b.dx || 0; y += b.dy || 0;
      let s = 1, rot = (b.rot || 0) * Math.PI / 180, a = 1;
      const anim = b.anim || 'unfold';
      if (anim === 'unfold' || anim === 'pop') {
        // measured (seg0 B1.2): grows from ~8 % at the anchor with an ease-out quart over ~1.1 s, the centre travelling
        // from the anchor to its place; the tilt snaps in within 2 frames; exit = shrink back to the anchor (0.93 s)
        const gk = ctx.clamp((t - b.t) / (b.grow ?? 1.1));
        s = 0.08 + 0.92 * (1 - Math.pow(1 - gk, 4));
        const ek = until != null ? ctx.clamp((t - (until - (b.exit ?? 0.93))) / (b.exit ?? 0.93)) : 0;
        if (ek > 0) s *= 1 - ctx.E.inQuad(ek) * 0.92;
        const [ax, ay] = b.leader?.to ? P(b.leader.to[0], b.leader.to[1]) : (b.from ? P(b.from[0], b.from[1]) : [x, y]);
        const m = Math.min(1, (s - 0.08) / 0.92);
        x = ax + (x - ax) * m; y = ay + (y - ay) * m;
        rot = rot * ctx.clamp((t - b.t) / (2 / 30));
        a = 1;
      }
      else if (anim === 'slide-left') { x += (1 - ctx.E.outCubic(ctx.clamp((t - b.t) / (b.slide ?? 1.4)))) * 1500; }
      else if (anim === 'slide-right') { x -= (1 - ctx.E.outCubic(ctx.clamp((t - b.t) / (b.slide ?? 1.4)))) * 1500; }
      if (b.wobble) {                                       // never still: +-1 deg, +-3 px, ~2 s period
        rot += Math.sin((t - b.t) * Math.PI * 0.95 + (b.seed || 0)) * 0.017;
        x += Math.sin((t - b.t) * 2.3 + 1) * 3; y += Math.cos((t - b.t) * 1.9) * 3;
      }
      else if (anim === 'drop') { y -= (1 - ctx.E.outBack(k, 1.3)) * 900; rot += (1 - k) * 0.25; }
      else if (anim === 'zoom') { s = 0.6 + 0.4 * ctx.E.outCubic(k); a = k; }
      // leader line first (under the card), drawn on from the place to the card
      if (b.leader && b.leader.to) {
        const [lx, ly] = P(b.leader.to[0], b.leader.to[1]);
        const lk = ctx.E.outCubic(ctx.clamp((t - b.t - (b.leader.delay ?? 0)) / (b.leader.dur ?? 0.35)));
        g.save(); g.globalAlpha = out;
        g.strokeStyle = b.leader.color || '#ffffff'; g.lineWidth = b.leader.width ?? 3; g.lineCap = 'round';
        g.shadowColor = 'rgba(0,0,0,0.5)'; g.shadowBlur = 6;
        g.beginPath(); g.moveTo(lx, ly); g.lineTo(lx + (x - lx) * lk, ly + (y - ly) * lk); g.stroke();
        g.fillStyle = b.leader.color || '#ffffff'; g.beginPath(); g.arc(lx, ly, b.leader.dot ?? 6, 0, Math.PI * 2); g.fill();
        g.restore();
      }
      g.save();
      g.globalAlpha = out * a;
      g.translate(x, y); g.rotate(rot); g.scale(s, s);
      const W2 = w + fr.width * 2, H2 = h + fr.width * 2 + (b.polaroid ? fr.width * 3 : 0);
      if (b.shadow) { g.shadowColor = 'rgba(0,0,0,0.55)'; g.shadowBlur = 20; g.shadowOffsetX = 8; g.shadowOffsetY = 8; }
      g.fillStyle = fr.color;
      ctx.D.rrect(g, -W2 / 2, -H2 / 2, W2, H2, fr.radius); g.fill();
      g.shadowColor = 'transparent';
      // the photo with a slow push inside the frame
      g.save();
      ctx.D.rrect(g, -w / 2, -H2 / 2 + fr.width, w, h, Math.max(0, fr.radius - fr.width)); g.clip();
      const kb = 1 + (b.kenburns ?? 0.04) * ctx.clamp((t - b.t) / Math.max(1, (until ?? b.t + 5) - b.t));
      g.scale(kb, kb);
      ctx.D.drawCover(g, img, -w / 2, -H2 / 2 + fr.width, w, h, b.focus || [0.5, 0.5]);
      g.restore();
      if (b.neon) { g.strokeStyle = b.neon; g.lineWidth = 4; g.shadowColor = b.neon; g.shadowBlur = 14; ctx.D.rrect(g, -W2 / 2, -H2 / 2, W2, H2, fr.radius); g.stroke(); g.shadowBlur = 0; }
      g.restore();
      if (b.caption && b.caption.text) {
        const ck = ctx.clamp((t - b.t - (b.caption.delay ?? 0.25)) / 0.3);
        if (ck > 0) {
          const size = b.caption.size ?? 34, text = b.caption.upper === false ? b.caption.text : b.caption.text.toUpperCase();
          g.save(); g.globalAlpha = out * ctx.clamp(ck * 3);
          g.font = ctx.D.font(fnt, size);
          const tw = g.measureText(text).width, bw = tw + 28, bh = size + 12;
          const cy = y + (H2 / 2) * s - bh * 0.35;
          g.translate(x, cy); g.rotate(rot); g.scale(ctx.E.outBack(ck, 2), ctx.E.outBack(ck, 2));
          g.fillStyle = '#ffffff'; g.fillRect(-bw / 2, -bh / 2, bw, bh);
          g.strokeStyle = '#000000'; g.lineWidth = 4; g.strokeRect(-bw / 2, -bh / 2, bw, bh);
          g.fillStyle = '#000000'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, 0, size * 0.06);
          g.restore();
        }
      }
    },
  };
}
