// split — a second map slides in as a framed panel (right/left/top) with its own camera and its own beats, to compare
// two places side by side ("3,011 MILES" next to the canal route; US vs Liberia ship counts).
// beat: {t, device:'split', side:'right', w:0.36 (of the screen), camera:{start:{lon,lat,zoom}, moves:[...] (t relative)},
//        border:{color:'#43f0c8', width:6, glow:16}, beats:[...nested map beats, t relative to the split],
//        dim_main:0.25, in:0.45, until, out:0.4}
import { Track, projector } from '../camera.js';
import { DEVICES } from './index.js';
export const z = 90;
export function create(b, ctx) {
  const photo = b.image ? ctx.images[b.image] : null;
  const side = b.side || 'right', frac = b.w ?? (photo ? 0.54 : 0.52);
  const tin = b.in ?? 3.1, tout = b.out ?? 1.2, until = b.until ?? null;
  const cam = new Track(b.camera || { start: { lon: 0, lat: 0, zoom: 3 } }, 1920, 1080);
  const kids = [];
  for (const nb of (b.beats || [])) {
    const mod = DEVICES[nb.device];
    if (!mod) continue;
    const inst = mod.create({ ...nb, t: b.t + (nb.t || 0), until: nb.until != null ? b.t + nb.until : (until ?? null) }, ctx);
    if (inst) kids.push({ z: nb.z ?? inst.z ?? mod.z ?? 50, inst });
  }
  kids.sort((p, q) => p.z - q.z);
  if (b.sfx !== false) ctx.sfx('whoosh', b.t, b.db ?? -12);
  const border = { color: '#ffffff', width: 12, top: 7, glow: 0, ...(b.border || {}) };
  function rect(t) {
    const u = ctx.clamp((t - b.t) / (photo ? (b.in ?? 1.9) : tin));
    const k = 1 - Math.pow(1 - u, 3);
    const ko = until != null && t > until - tout ? ctx.E.inQuad(ctx.clamp((t - (until - tout)) / tout)) : 0;
    const w = Math.round(1920 * frac), h = 1080;
    const off = (1 - k + ko) * (w + 40);
    if (side === 'left') return { x: -off, y: 0, w, h };
    return { x: 1920 - w + off, y: 0, w, h };
  }
  function proj(t) {
    const s = cam.at(t - b.t);
    const r = rect(t);
    // the inset camera centres on the panel, not on the screen
    const P = projector({ ...s, ox: (s.ox || 0) + (r.x + r.w / 2 - 960), oy: s.oy || 0 }, 1920, 1080);
    return { P, r };
  }
  return {
    async prepare(t) {
      if (photo || t < b.t || (until != null && t > until)) return;
      const { P } = proj(t);
      if (ctx.base) { await ctx.base.prepareCoarse(P); await ctx.base.prepare(P); }
    },
    draw(g, t) {
      if (t < b.t || (until != null && t > until)) return;
      const { P, r } = proj(t);
      if (b.dim_main) { g.fillStyle = `rgba(0,0,0,${(b.dim_main) * ctx.clamp((t - b.t) / tin)})`; g.fillRect(0, 0, 1920, 1080); }
      g.save();
      g.beginPath(); g.rect(r.x, r.y, r.w, r.h); g.clip();
      if (photo) { ctx.D.drawCover(g, photo, r.x, 0, 1920 - r.x, 1080, b.focus || [0.5, 0.5]); }
      else if (ctx.base) ctx.base.draw(g, P);
      for (const kd of kids) { g.save(); kd.inst.draw(g, t, P); g.restore(); }
      g.restore();
      // the frame: a white edge on the inner side and thin top/bottom borders, plus the panel's own imagery credit
      g.save();
      g.fillStyle = border.color;
      if (border.glow) { g.shadowColor = border.color; g.shadowBlur = border.glow; }
      g.fillRect(side === 'left' ? r.x + r.w - border.width : r.x, 0, border.width, 1080);
      g.fillRect(r.x, 0, r.w, border.top); g.fillRect(r.x, 1080 - border.top, r.w, border.top);
      g.restore();
      if (ctx.tl.credit && ctx.tl.credit.text) {
        g.save(); g.globalAlpha = 0.5; g.font = `italic 15px ${ctx.tl.credit.family || 'sans-serif'}`; g.fillStyle = '#fff';
        g.fillText(ctx.tl.credit.text, r.x + 32, 1038); g.restore();
      }
    },
  };
}
