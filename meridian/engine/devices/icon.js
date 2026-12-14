// icon — a round badge with a glyph (Font Awesome path or an image: emoji, logo, flag, 3D icon), one or many.
// beat: {t, device:'icon', at:[lon,lat] | x,y | at:[[lon,lat],...] (scatter), icon:'person' | image:'key',
//        style:'white'|'black'|'red'|'green'|'plain', size:56, ring:{color,width}, anim:'pop'|'drop'|'spin',
//        stagger:0.07, in:0.3, until, out:0.2, wobble:false, shadow:true}
// Styles (reference): white disc + black glyph, black disc + white glyph, red disc + white line glyph, green disc.
export const z = 62;
const STY = {
  // measured (seg0 B1.5): pure #000 disc, #fff pictogram ~62 % of the disc, no outline, no shadow
  white: { bg: '#ffffff', fg: '#000000', ring: null, glyph: 0.6 },
  black: { bg: '#000000', fg: '#ffffff', ring: null, glyph: 0.62, noShadow: true },
  red: { bg: '#9f0000', fg: '#ffffff', ring: null, glyph: 0.73, noShadow: true, ahead: true },
  green: { bg: '#6ee03a', fg: '#0d2a08', ring: { color: '#0d2a08', width: 3 } },
  plain: { bg: null, fg: '#ffffff', ring: null },
  bubble: { bg: '#ffffff', fg: '#111111', ring: null, ellipse: 1.12, noShadow: false },
};
export function create(b, ctx) {
  const sty = { ...(STY[b.style || 'white'] || STY.white), ...(b.colors || {}) };
  if (b.ring !== undefined) sty.ring = b.ring;
  const size = b.size ?? 56;
  const pts = Array.isArray(b.at?.[0]) ? b.at : [b.at || null];
  // a scatter gets the reference's spread of sizes (log-normal, max/min ~5x, one big one), deterministic per beat
  const sizes = pts.map((_, i) => {
    if (b.sizes) return b.sizes[i] ?? size;
    if (pts.length < 4 || b.vary === false) return size;
    const r = Math.sin((i + 1) * 12.9898 + (b.seed || 3) * 78.233) * 43758.5453;
    const u = r - Math.floor(r);
    return i === (b.big ?? Math.floor(pts.length / 2)) ? size * 2.1 : size * (0.55 + 0.75 * u);
  });
  const stagger = b.stagger ?? 0.07, tin = b.in ?? 0.32, tout = b.out ?? 0.2, until = b.until ?? null;
  const fa = b.icon ? ctx.tl.icons?.[b.icon] : null;     // {d, vb}
  const path = fa ? new Path2D(fa.d) : null;
  const vb = fa ? fa.vb.split(/\s+/).map(Number) : null;
  const img = b.image ? ctx.images[b.image] : null;
  pts.forEach((_, i) => { if (b.sfx !== false && i < 6) ctx.sfx(b.sfx || 'pop', b.t + i * stagger, (b.db ?? -15) - i * 1.5); });
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const out = until != null ? ctx.env(t, b.t, 0, until, sty.ellipse ? 1.2 : tout, 'linear', 'linear') : 1;
      if (out <= 0.001) return;
      pts.forEach((p, i) => {
        const t0 = b.t + i * stagger;
        if (t < t0) return;
        const k = ctx.clamp((t - t0) / tin);
        let s = 1 - Math.pow(0.8, Math.max(0, t - t0) / 0.1 * 1.6), dy = 0, rot = 0;
        let iris = 1;
        if (img && !sty.bg && !b.anim) {             // emoji: 0.2 s scale-in with ~7 % overshoot (seg3 B1.4)
          const u = ctx.clamp((t - t0) / 0.27);
          s = u < 0.75 ? 1.07 * ctx.E.outCubic(u / 0.75) : 1.07 - 0.07 * ctx.E.inOutQuad((u - 0.75) / 0.25);
        }
        if (sty.ellipse) {                          // bubbles (seg2 2c): born as a 7 px dot, cubic-out ~1.7 s, glyph 2x -> 1x
          const gk = ctx.clamp((t - t0) / (b.grow ?? 1.7));
          s = 0.035 + 0.965 * ctx.E.outCubic(gk);
          iris = 2 - ctx.E.outCubic(gk);
        } else if (b.anim === 'grow' || (!b.anim && sty.bg === '#000000')) {
          // measured: a white dot (frame 0-4) turns into the black disc, which grows ease-out cubic ~1.1 s to 90 %
          s = ctx.E.outCubic(ctx.clamp((t - t0) / (b.grow ?? 1.25)));
        }
        if (b.anim === 'drop') { s = 1; dy = -(1 - ctx.E.outBack(k, 1.4)) * 60; }
        if (b.anim === 'spin') rot = (1 - ctx.E.outCubic(k)) * -Math.PI;
        if (b.wobble) rot += Math.sin((t - t0) * 5.5) * 0.06;
        const [x, y] = p ? P(p[0], p[1]) : [b.x ?? 960, b.y ?? 540];
        const ms = p && !(img && !sty.bg) ? ctx.mapScale(b, P) : 1;
        const sz = sizes[i] * ms;
        g.save();
        g.translate(x + (b.dx || 0) * ms, y + (b.dy || 0) * ms + dy);
        g.rotate(rot);
        const early = ctx.clamp((t - t0) / 0.14);                 // the white seed dot before the disc
        if (sty.bg === '#000000' && early < 1 && b.anim !== 'pop') {
          g.globalAlpha = out; g.fillStyle = '#ffffff';
          g.beginPath(); g.arc(0, 0, 2 + 12 * early, 0, Math.PI * 2); g.fill();
          g.restore(); return;
        }
        g.scale(s, s);
        g.globalAlpha = out * ctx.clamp(k * 4);
        const r = sz / 2;
        const size = sz;
        if (sty.bg) {
          if (b.shadow !== false && !sty.noShadow) { g.shadowColor = 'rgba(0,0,0,0.5)'; g.shadowBlur = 10; g.shadowOffsetY = 3; }
          g.fillStyle = sty.bg; g.beginPath();
          if (sty.ellipse) g.ellipse(0, 0, r, r / sty.ellipse, 0, 0, Math.PI * 2); else g.arc(0, 0, r, 0, Math.PI * 2);
          g.fill();
          g.shadowColor = 'transparent';
          if (sty.ring) { g.strokeStyle = sty.ring.color; g.lineWidth = sty.ring.width; g.beginPath(); g.arc(0, 0, r - sty.ring.width / 2, 0, Math.PI * 2); g.stroke(); }
        }
        if (img) {
          const k2 = (b.image_scale ?? (sty.bg ? 0.66 : 1.0)) * size;
          const ar = img.width / img.height;
          const w = ar >= 1 ? k2 : k2 * ar, h = ar >= 1 ? k2 / ar : k2;
          if (b.clip_circle) { g.beginPath(); g.arc(0, 0, r - 1, 0, Math.PI * 2); g.clip(); g.drawImage(img, -r, -r, size, size); }
          else {
            if (!sty.bg && b.shadow !== false) { g.shadowColor = 'rgba(0,0,0,0.45)'; g.shadowBlur = 12; g.shadowOffsetY = 4; }
            g.drawImage(img, -w / 2, -h / 2, w, h);
          }
        } else if (path) {
          if (sty.ellipse) { g.beginPath(); g.ellipse(0, 0, r - 1, r / sty.ellipse - 1, 0, 0, Math.PI * 2); g.clip(); }
          let ahead = 1;
          if (sty.ahead) { const ga = ctx.clamp((t - t0) / 0.3); ahead = 1 + (1.64 - 1) * (1 - ga) / Math.max(0.3, s); }
          const gw = size * (b.glyph ?? sty.glyph ?? 0.52) * (typeof iris === 'number' ? iris : 1) * Math.min(1.64, ahead);
          const sc = gw / Math.max(vb[2], vb[3]);
          g.save();
          g.scale(sc, sc);
          g.translate(-vb[0] - vb[2] / 2, -vb[1] - vb[3] / 2);
          g.fillStyle = sty.fg;
          g.fill(path);
          g.restore();
        }
        g.restore();
      });
    },
  };
}
