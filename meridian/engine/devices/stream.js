// stream — a lane of icon bubbles flying from a source to a target (silver shipped to Spain, migrants, exports).
// beat: {t, device:'stream', from:[[lon,lat],...] (spawn points, used in turn) | [lon,lat], to:[lon,lat],
//        icon:'coins' | image:'key', every:0.67, travel:4.6, size:70, until, style:'white'|'black'}
export const z = 61;
export function create(b, ctx) {
  const spawns = Array.isArray(b.from?.[0]) ? b.from : [b.from];
  const to = b.to, every = b.every ?? 0.67, travel = b.travel ?? 4.6, size0 = b.size ?? 70;
  const fa = b.icon ? ctx.tl.icons?.[b.icon] : null;
  const path = fa ? new Path2D(fa.d) : null, vb = fa ? fa.vb.split(/\s+/).map(Number) : null;
  const img = b.image ? ctx.images[b.image] : null;
  const dark = b.style === 'black';
  const until = b.until ?? (b.t + 8);
  const n = Math.max(1, Math.floor((until - b.t) / every));
  if (b.sfx !== false) for (let k = 0; k < Math.min(n, 6); k++) ctx.sfx('pop', b.t + k * every, (b.db ?? -19) - k);
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const ms = ctx.mapScale(b, P, 0.5, 2);
      for (let k = 0; k < n; k++) {
        const t0 = b.t + k * every;
        const lt = t - t0;
        if (lt < 0 || lt > travel + 0.4) continue;
        const sp = spawns[k % spawns.length];
        const u = Math.min(1, lt / travel);
        const lon = sp[0] + (to[0] - sp[0]) * u, lat = sp[1] + (to[1] - sp[1]) * u;
        const [x, y] = P(lon, lat);
        const born = 1 - Math.pow(0.88, Math.max(0, lt) * 30);               // ~1 s ease-out
        const gone = lt > travel ? 1 - ctx.E.inQuad(ctx.clamp((lt - travel) / 0.4)) : 1;
        const d = size0 * ms * (0.3 + 0.7 * born) * gone;
        if (d < 1) continue;
        g.save();
        g.globalAlpha = (0.3 + 0.7 * born);
        g.fillStyle = dark ? '#000000' : '#fdfdfd';
        g.beginPath(); g.arc(x, y, d / 2, 0, Math.PI * 2); g.fill();
        if (img) { const s = d * 0.62; g.drawImage(img, x - s / 2, y - s / 2 + d * 0.03, s, s * img.height / img.width); }
        else if (path) {
          const sc = d * 0.58 / Math.max(vb[2], vb[3]);
          g.translate(x, y + d * 0.03); g.scale(sc, sc); g.translate(-vb[0] - vb[2] / 2, -vb[1] - vb[3] / 2);
          g.fillStyle = dark ? '#ffffff' : '#9a9a9a'; g.fill(path);
        }
        g.restore();
      }
    },
  };
}
