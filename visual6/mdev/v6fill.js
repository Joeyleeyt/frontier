// v6fill — role ink for the v6 map families (VISUAL_SYSTEMS §2.2, §2.4). Served next to MERIDIAN's own devices by
// visual6/maprun.py (meridian/engine is not edited).
//   affine {mul:[r,g,b], add:[r,g,b]}: a gradient map from the dark ink to the light ink — the satellite's relief
//     stays visible (G4); color + alpha: a flat ink (flat two-tone families, opaque).
//   reveal 'fade' (4-23 f ON the noun, `in` s) | 'bleed' (ink bleeds in from one side with an organic edge, 1.3 s, y13)
//   boost (no color): saturation lift inside the border only (y11: sat x1.6 +5 % value), lift = soft-light white
//   isolate {dark, desat}: everything OUTSIDE the target dims and desaturates first (y13 00:00.8: L 66->42, sat .47->.22)
//   outline {color, width, halo, draw}: constant screen width, optional draw-on (s)
// beat: {t, device:'v6fill', target, affine | color, alpha, in, reveal, dir:[dx,dy], isolate, outline, until, out}
export const z = 20;
export function create(b, ctx) {
  const ids = Array.isArray(b.target) ? b.target : [b.target];
  const rings = [];
  for (const id of ids) { const f = ctx.feats[id]; if (f) for (const r of f.rings) rings.push(r); }
  if (!rings.length) { console.warn('v6fill: no feature', b.target); return null; }
  const tin = b.in ?? (b.reveal === 'bleed' ? 1.3 : 0.45), until = b.until ?? null, tout = b.out ?? 0.5;
  const dir = b.dir || [1, 0.25];
  const rnd = (k) => { const x = Math.sin(k * 127.1 + (b.seed ?? 3) * 311.7) * 43758.5453; return x - Math.floor(x); };
  const waves = [0, 1, 2, 3, 4].map((i) => ({ f: 2 + i * 3.1 + rnd(i) * 2, p: rnd(i + 9) * 6.28, a: 0.5 / (i + 1) }));
  if (b.sfx !== false) ctx.sfx(b.sfx || 'fill', b.t, b.db ?? -16);
  return {
    z: b.z ?? z,
    draw(g, t, P) {
      if (t < b.t - (b.isolate ? 0.8 : 0)) return;
      const ex = until != null ? ctx.env(t, b.t - 1, 0, until, tout, 'linear', 'inOutQuad') : 1;
      if (ex <= 0.001) return;
      const lt = t - b.t;
      const { path } = ctx.D.ringsPath(P, rings, true);
      if (b.isolate) {                                   // the rest of the world steps back before the ink lands
        const k = ex * ctx.ease('inOutQuad', (lt + 0.8) / 0.8);
        const outside = new Path2D(); outside.rect(-10, -10, 1940, 1100); outside.addPath(path);
        g.save(); g.clip(outside, 'evenodd');
        g.globalCompositeOperation = 'saturation'; g.globalAlpha = k * (b.isolate.desat ?? 0.55);
        g.fillStyle = '#808080'; g.fillRect(0, 0, 1920, 1080);
        g.globalCompositeOperation = 'source-over'; g.globalAlpha = k * (b.isolate.dark ?? 0.36);
        g.fillStyle = '#000'; g.fillRect(0, 0, 1920, 1080);
        g.restore();
      }
      if (lt < 0) return;
      let fa = ex, front = null;
      if (b.reveal === 'bleed') {
        // screen bbox of the target, a noisy front moving along dir
        let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
        for (const r of rings) for (const q of r) { const [x, y] = P(q[0], q[1]); x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
        const n = Math.hypot(dir[0], dir[1]) || 1, ux = dir[0] / n, uy = dir[1] / n, vx = -uy, vy = ux;
        const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, R = Math.hypot(x1 - x0, y1 - y0) / 2 + 40;
        const p = ctx.ease([0.2, 0, 0.25, 1], lt / tin);
        const s = -R + 2 * R * p;                        // front position along dir from the centre
        front = new Path2D();
        const N = 48;
        for (let i = 0; i <= N; i++) {
          const v = -R + 2 * R * i / N;
          let w = 0; for (const W of waves) w += W.a * Math.sin(W.f * i / N * 6.28 + W.p + lt * 1.7);
          const d = s + w * 26 * (1 - p * 0.6);
          const x = cx + ux * d + vx * v, y = cy + uy * d + vy * v;
          if (i === 0) front.moveTo(x, y); else front.lineTo(x, y);
        }
        front.lineTo(cx - ux * R * 1.2 + vx * R, cy - uy * R * 1.2 + vy * R);
        front.lineTo(cx - ux * R * 1.2 - vx * R, cy - uy * R * 1.2 - vy * R);
        front.closePath();
      } else {
        fa = ex * ctx.ease('inOutQuad', lt / tin);
      }
      if (fa > 0.001) {
        g.save(); g.clip(path, 'nonzero'); if (front) g.clip(front, 'nonzero');
        if (b.affine) {
          const m = b.affine.mul, a = b.affine.add;
          g.globalCompositeOperation = 'multiply'; g.globalAlpha = fa;
          g.fillStyle = `rgb(${Math.round(m[0] * 255)},${Math.round(m[1] * 255)},${Math.round(m[2] * 255)})`; g.fillRect(0, 0, 1920, 1080);
          g.globalCompositeOperation = 'lighter';
          g.fillStyle = `rgb(${a[0]},${a[1]},${a[2]})`; g.fillRect(0, 0, 1920, 1080);
        } else if (b.boost && !b.color) {
          // subject lift without a hue: saturation x~1.6 + a little value, texture kept (y11 00:01)
          g.globalCompositeOperation = 'saturation'; g.globalAlpha = fa * b.boost;
          g.fillStyle = '#ff2000'; g.fillRect(0, 0, 1920, 1080);
          g.globalCompositeOperation = 'soft-light'; g.globalAlpha = fa * (b.lift ?? 0.25);
          g.fillStyle = '#ffffff'; g.fillRect(0, 0, 1920, 1080);
        } else {
          g.globalCompositeOperation = b.blend || 'source-over';
          g.globalAlpha = fa * (b.alpha ?? 1); g.fillStyle = b.color || '#E04626'; g.fillRect(0, 0, 1920, 1080);
        }
        g.restore();
      }
      const ol = b.outline;
      if (ol && (ol.width ?? 3) > 0) {
        const oa = ex * ctx.ease('easyOut', (lt - (ol.delay ?? 0)) / (ol.in ?? 0.5));
        const glow = (ol.halo ?? 0) > 0 ? [{ blur: ol.halo * 3, alpha: 0.7, width: (ol.width ?? 3) + ol.halo }] : [];
        if (oa > 0.001) ctx.D.glowStroke(g, path, { color: ol.color || '#ffffff', width: ol.width ?? 3, glow, alpha: oa * (ol.alpha ?? 1) });
      }
    },
  };
}
