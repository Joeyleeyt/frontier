// route — a line over the map that draws itself on: solid glow (highway, rail), dashed (fleet), dotted (voyage),
// thick flow (Gulf Stream) with an arrow head; optional label riding along the line.
// beat: {t, device:'route', path:[[lon,lat],...] | from:[lon,lat], to:[lon,lat], bend:0.2, style:'solid'|'dash'|'dot'|'flow', color:'#ffd21f', width:4,
//        glow:12, draw:1.6 (s), ease:'easy', arrow:false, smooth:2, label:{text,size,offset}, in, until, out}
import { mercX, mercY, lonOf, latOf } from '../camera.js';
export const z = 40;
// a bowed arc between two places (bend = bulge as a fraction of the distance, + = left of travel)
function arcPath(a, c, bend = 0.2, n = 64) {
  const ax = mercX(a[0]), ay = mercY(a[1]);
  let cx = mercX(c[0]); const cy = mercY(c[1]);
  if (cx - ax > 0.5) cx -= 1; else if (ax - cx > 0.5) cx += 1;
  const mx = (ax + cx) / 2, my = (ay + cy) / 2, dx = cx - ax, dy = cy - ay;
  const kx = mx + dy * bend, ky = my - dx * bend;            // control point off the chord
  const out = [];
  for (let i = 0; i <= n; i++) {
    const u = i / n, x = (1 - u) * (1 - u) * ax + 2 * (1 - u) * u * kx + u * u * cx, y = (1 - u) * (1 - u) * ay + 2 * (1 - u) * u * ky + u * u * cy;
    out.push([lonOf(x), latOf(y)]);
  }
  return out;
}
export function create(b, ctx) {
  if (!b.path && b.from && b.to) b = { ...b, path: arcPath(b.from, b.to, b.bend ?? 0.2), smooth: 0 };
  if (!b.path || b.path.length < 2) return null;
  const style = b.style || 'solid';
  const color = b.color || (style === 'dash' ? '#f1b930' : style === 'dot' ? '#43a8fd' : '#faea23');
  // measured (seg2 2a): solid route core #faea23 3-4 px, soft glow ~5-6 px at ~20 %, miter joins, butt ends, drawn with an
  // ease-in-out over ~1.9 s starting on the word; a white route gets a 14 px white dot where it starts
  const width = b.width ?? (style === 'flow' ? 16 : style === 'dot' ? 5 : 4);
  const draw = b.draw ?? 1.9, until = b.until ?? null, tout = b.out ?? 0.35;
  const pts = b.smooth === 0 ? b.path : ctx.D.chaikin(b.path, b.smooth ?? 2);
  if (b.sfx !== false) ctx.sfx(b.sfx || 'draw', b.t, b.db ?? -16, { dur: draw });
  const lab = b.label ? { size: 34, ...b.label } : null;
  const fnt = ctx.fonts[(lab && lab.font) || 'heavy'] || { family: 'sans-serif', weight: '900' };
  return {
    draw(g, t, P) {
      if (t < b.t) return;
      const out = until != null ? ctx.env(t, b.t, 0, until, tout) : 1;
      if (out <= 0.001) return;
      const pl = ctx.D.polyline(P, pts);
      const p = ctx.ease(b.ease || 'inOutQuad', (t - b.t) / draw);
      const d = pl.len * p;
      // trim: after `trim_at` s the tail follows the head along the same path over `trim` s (seg1 B1.3 flow line)
      const d0 = b.trim ? pl.len * ctx.ease('inOutQuad', (t - b.t - (b.trim_at ?? draw + 0.2)) / b.trim) : 0;
      if (b.trim && d0 >= pl.len - 0.5) return;
      const sub = ctx.D.subPath(pl, d0, d);
      g.save();
      g.globalAlpha = out;
      if (style === 'flow') {
        const wv = width * (b.map_scale === false ? 1 : ctx.mapScale(b, P, 0.2, 4));
        g.globalAlpha = (b.alpha ?? 0.65) * out;
        ctx.D.glowStroke(g, sub, { color, width: wv, glow: [{ blur: b.glow ?? 38, alpha: 0.75, width: wv + 6 }], cap: 'round' });
        g.globalAlpha = out;
      } else if (style === 'dot') {
        // map-space pitch, re-sampled in x2 steps so the screen pitch stays between ~14 and ~27 px
        let pitch = 20 * ctx.mapScale(b, P, 0.05, 20);
        while (pitch < 14) pitch *= 2;
        while (pitch > 27) pitch /= 2;
        const side = pitch * 0.47;
        g.save(); g.fillStyle = color; g.shadowColor = color; g.shadowBlur = 8;
        for (let s0 = pitch / 2; s0 < d; s0 += pitch) {
          const q = ctx.D.along(pl, s0);
          g.save(); g.translate(q.x, q.y); g.rotate(q.a); g.fillRect(-side / 2, -side / 2, side, side); g.restore();
        }
        g.restore();
      } else if (style === 'dash') {
        ctx.D.glowStroke(g, sub, { color, width, dash: [10, 10], cap: 'butt', glow: [{ blur: b.glow ?? 8, alpha: 0.55, width: width + 1 }] });
      } else {
        ctx.D.glowStroke(g, sub, { color, width, cap: 'butt', join: 'miter', glow: [{ blur: b.glow ?? 6, alpha: 0.35, width: width + 2 }] });
      }
      if (b.comet) {
        const c0 = b.comet.t ?? (draw + 0.8), cd = b.comet.dur ?? 3.5, cl = b.comet.len ?? 0.35;
        const k = (t - b.t - c0) / cd;
        if (k > 0 && k < 1) {
          const head = pl.len * ctx.E.inOutQuad(Math.min(1, k * 1.15)), tail = Math.max(0, head - pl.len * cl * Math.min(1, k * 3));
          const cs = ctx.D.subPath(pl, tail, head);
          ctx.D.glowStroke(g, cs, { color: b.comet.color || '#f0cc1e', width: width + 0.5, cap: 'round', glow: [{ blur: 8, alpha: 0.7, width: width + 2 }] });
        }
      }
      if (b.dot_start) {
        const [x0, y0] = pl.pts[0];
        g.save(); g.fillStyle = b.dot_color || '#ffffff'; g.shadowColor = b.dot_color || '#ffffff'; g.shadowBlur = 8;
        g.beginPath(); g.arc(x0, y0, 7, 0, Math.PI * 2); g.fill(); g.restore();
      }
      if (b.arrow && d > 2) {
        const h = ctx.D.along(pl, d);
        const s = b.arrow_size ?? width * 2.6;
        g.translate(h.x, h.y); g.rotate(h.a);
        g.fillStyle = color; g.shadowColor = color; g.shadowBlur = b.glow ?? 12;
        g.beginPath(); g.moveTo(s * 0.9, 0); g.lineTo(-s * 0.6, -s * 0.75); g.lineTo(-s * 0.3, 0); g.lineTo(-s * 0.6, s * 0.75); g.closePath(); g.fill();
        g.setTransform(1, 0, 0, 1, 0, 0);
      }
      g.restore();
      if (lab && d > 1) {
        const lp = ctx.clamp(((t - b.t) - (lab.delay ?? draw * 0.5)) / 0.5);
        if (lp > 0) {
          // label rides along the drawn line, offset to one side
          const off = lab.offset ?? -(width + lab.size * 0.55);
          const shifted = pl.pts.map((q, i) => {
            const a = ctx.D.along(pl, pl.cum[i]).a;
            return [q[0] + Math.sin(a) * off, q[1] - Math.cos(a) * off];
          });
          const spl = { pts: shifted, ...cumOf(shifted) };
          const txt = (lab.upper === false ? lab.text : lab.text.toUpperCase());
          const nch = [...txt].length;
          // seg2 2d: a left-to-right soft wipe over ~0.5 s (front ~3 letters), oblique, soft dark halo, rides the map
          const ms = lab.map_scale === false ? 1 : ctx.mapScale({ ...b, t: b.t + (lab.delay ?? draw * 0.5) }, P, 0.6, 1.8);
          ctx.D.textOnPath(g, spl, txt, { size: lab.size * ms, fnt, fill: lab.color || '#ffffff', stroke: lab.color || '#ffffff',
            strokeW: Math.max(1.2, lab.size * ms * 0.03), shadow: { color: 'rgba(0,0,0,0.35)', blur: 12, dx: 0, dy: 0 },
            tracking: 1, at: spl.len * (lab.at ?? 0.5),
            perGlyph: (i) => ({ a: ctx.clamp((lp * (nch + 3) - i) / 3) * out, s: 1, dy: 0, skew: lab.italic ? -0.21 : 0 }) });
        }
      }
    },
  };
}
function cumOf(pts) {
  const c = [0];
  for (let i = 1; i < pts.length; i++) c.push(c[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  return { cum: c, len: c[c.length - 1] };
}
