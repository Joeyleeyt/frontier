// MERIDIAN drawing helpers (Canvas 2D). Screen space is 1920x1080; sizes in px at 1080p.
import { clamp } from './ease.js';

// ---- geometry -------------------------------------------------------------------------------------------
// rings: [[lon,lat],...] in lon/lat -> a Path2D in screen space for projector P (plus per-ring lengths for draw-on)
export function ringsPath(P, rings, closed = true) {
  const path = new Path2D();
  const lens = [];
  let total = 0;
  for (const r of rings) {
    let len = 0, px = 0, py = 0;
    for (let i = 0; i < r.length; i++) {
      const [x, y] = P(r[i][0], r[i][1]);
      if (i === 0) path.moveTo(x, y); else { path.lineTo(x, y); len += Math.hypot(x - px, y - py); }
      px = x; py = y;
    }
    if (closed && r.length > 2) {
      const [x0, y0] = P(r[0][0], r[0][1]);
      len += Math.hypot(x0 - px, y0 - py);
      path.closePath();
    }
    lens.push(len); total += len;
  }
  return { path, lens, total };
}

// screen-space polyline from lon/lat points; returns points + cumulative lengths
export function polyline(P, pts) {
  const out = [], cum = [0];
  for (let i = 0; i < pts.length; i++) {
    const p = P(pts[i][0], pts[i][1]);
    out.push(p);
    if (i) cum.push(cum[i - 1] + Math.hypot(p[0] - out[i - 1][0], p[1] - out[i - 1][1]));
  }
  return { pts: out, cum, len: cum[cum.length - 1] || 0 };
}

// point + tangent angle at distance d along a screen polyline (extrapolates straight past both ends)
export function along(pl, d) {
  const { pts, cum } = pl;
  if (pts.length < 2) return { x: pts[0]?.[0] || 0, y: pts[0]?.[1] || 0, a: 0 };
  const n = pts.length;
  if (d <= 0) {
    const a = Math.atan2(pts[1][1] - pts[0][1], pts[1][0] - pts[0][0]);
    return { x: pts[0][0] + Math.cos(a) * d, y: pts[0][1] + Math.sin(a) * d, a };
  }
  if (d >= pl.len) {
    const a = Math.atan2(pts[n - 1][1] - pts[n - 2][1], pts[n - 1][0] - pts[n - 2][0]), e = d - pl.len;
    return { x: pts[n - 1][0] + Math.cos(a) * e, y: pts[n - 1][1] + Math.sin(a) * e, a };
  }
  let lo = 1, hi = cum.length - 1;
  while (lo < hi) { const m = (lo + hi) >> 1; if (cum[m] < d) lo = m + 1; else hi = m; }
  const i = lo;
  const s0 = cum[i - 1], s1 = cum[i], f = s1 > s0 ? (d - s0) / (s1 - s0) : 0;
  const [x0, y0] = pts[i - 1], [x1, y1] = pts[i];
  return { x: x0 + (x1 - x0) * f, y: y0 + (y1 - y0) * f, a: Math.atan2(y1 - y0, x1 - x0) };
}

// a text baseline: straight (R = null) or a circular arc of radius R (>0 rainbow, <0 smile), centred on C, rotated by
// rot degrees, `len` px long. Always runs left -> right on screen so glyphs stay upright.
export function baseline(C, len, rot = 0, R = null, n = 48) {
  let th = rot * Math.PI / 180;
  if (Math.cos(th) < -1e-6) { th += Math.PI; if (R) R = -R; }
  const ct = Math.cos(th), st = Math.sin(th);
  const pts = [];
  if (!R || Math.abs(R) > 1e6) {
    pts.push([C[0] - ct * len / 2, C[1] - st * len / 2], [C[0] + ct * len / 2, C[1] + st * len / 2]);
  } else {
    const r = Math.abs(R), a = Math.min(len / r, Math.PI * 1.9);
    for (let i = 0; i <= n; i++) {
      const u = -a / 2 + a * (i / n);
      // local frame: x along the text, y down; rainbow centre below (0, r), smile centre above (0, -r)
      const lx = r * Math.sin(u), ly = R > 0 ? r * (1 - Math.cos(u)) : -r * (1 - Math.cos(u));
      pts.push([C[0] + lx * ct - ly * st, C[1] + lx * st + ly * ct]);
    }
  }
  const cum = [0];
  for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  return { pts, cum, len: cum[cum.length - 1] };
}

// width of a string set in font f at size with tracking (px)
export function textWidth(g, text, f, size, tracking = 0) {
  g.save(); g.font = font(f, size); setTracking(g, 0);
  let w = 0; for (const c of text) w += g.measureText(c).width + tracking;
  g.restore();
  return w - tracking;
}

// sub-polyline from 0 to d (for draw-on lines with round heads)
export function subPath(pl, d0, d1) {
  const path = new Path2D();
  const { pts, cum } = pl;
  if (pts.length < 2 || d1 <= d0) return path;
  const a = along(pl, d0);
  path.moveTo(a.x, a.y);
  for (let i = 1; i < pts.length; i++) {
    if (cum[i] <= d0) continue;
    if (cum[i] >= d1) break;
    path.lineTo(pts[i][0], pts[i][1]);
  }
  const b = along(pl, d1);
  path.lineTo(b.x, b.y);
  return path;
}

// smooth a polyline (Chaikin) for hand-drawn-looking routes
export function chaikin(pts, it = 2) {
  let p = pts;
  for (let k = 0; k < it; k++) {
    const q = [p[0]];
    for (let i = 0; i < p.length - 1; i++) {
      const [x0, y0] = p[i], [x1, y1] = p[i + 1];
      q.push([0.75 * x0 + 0.25 * x1, 0.75 * y0 + 0.25 * y1], [0.25 * x0 + 0.75 * x1, 0.25 * y0 + 0.75 * y1]);
    }
    q.push(p[p.length - 1]);
    p = q;
  }
  return p;
}

// ---- colour ---------------------------------------------------------------------------------------------
export function hexA(hex, a = 1) {
  if (!hex) return `rgba(0,0,0,${a})`;
  if (hex.startsWith('rgb')) return hex;
  let h = hex.replace('#', '');
  if (h.length === 3) h = h.split('').map((c) => c + c).join('');
  const n = parseInt(h.slice(0, 6), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}
export function mix(h1, h2, t) {
  const p = (h) => { let s = h.replace('#', ''); if (s.length === 3) s = s.split('').map((c) => c + c).join(''); const n = parseInt(s, 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
  const a = p(h1), b = p(h2);
  const c = a.map((v, i) => Math.round(v + (b[i] - v) * t));
  return '#' + c.map((v) => v.toString(16).padStart(2, '0')).join('');
}

// ---- strokes with glow -------------------------------------------------------------------------------------
// glow: [{blur, alpha, width}] layers drawn under the core line (additive-looking neon)
export function glowStroke(g, path, { color = '#ff2a2a', width = 3, glow = [], alpha = 1, dash = null, dashOffset = 0, cap = 'round', join = 'round', comp = null } = {}) {
  if (alpha <= 0.001) return;
  g.save();
  g.lineCap = cap; g.lineJoin = join;
  if (dash) { g.setLineDash(dash); g.lineDashOffset = dashOffset; }
  for (const L of glow) {
    g.globalAlpha = alpha * (L.alpha ?? 0.6);
    if (L.comp || comp) g.globalCompositeOperation = L.comp || comp;
    g.shadowColor = L.color || color;
    g.shadowBlur = L.blur ?? 12;
    g.strokeStyle = L.color || color;
    g.lineWidth = L.width ?? width;
    g.stroke(path);
  }
  g.shadowBlur = 0; g.shadowColor = 'transparent';
  g.globalCompositeOperation = 'source-over';
  g.globalAlpha = alpha;
  g.strokeStyle = color; g.lineWidth = width;
  g.stroke(path);
  g.restore();
}

// ---- boxes, chips --------------------------------------------------------------------------------------------
export function rrect(g, x, y, w, h, r) {
  r = Math.max(0, Math.min(r, w / 2, h / 2));
  g.beginPath();
  g.moveTo(x + r, y);
  g.arcTo(x + w, y, x + w, y + h, r);
  g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r);
  g.arcTo(x, y, x + w, y, r);
  g.closePath();
}

export function font(f, size) {
  const fam = f.family || f;
  const wt = f.weight || 'normal';
  return `${wt} ${Math.round(size * 100) / 100}px ${fam}`;
}

// text with letter tracking (canvas letterSpacing when available)
export function setTracking(g, px) {
  if ('letterSpacing' in g) g.letterSpacing = `${px}px`;
}

// draw text along a screen-space polyline, centred at distance `at` (px) from its start.
// per-glyph callback can animate each letter (scale/alpha/offset)
export function textOnPath(g, pl, text, { at = null, size = 60, fnt, fill = '#fff', stroke = null, strokeW = 0, shadow = null,
  tracking = 0, perGlyph = null, flip = 'auto', baseline = 0.35 } = {}) {
  g.save();
  g.font = font(fnt, size);
  setTracking(g, 0);
  const chars = [...text];
  const widths = chars.map((c) => g.measureText(c).width + tracking);
  const total = widths.reduce((a, b) => a + b, 0) - tracking;
  let start = (at ?? pl.len / 2) - total / 2;
  // keep text upright: if the path runs right-to-left, walk it backwards
  let rev = false;
  if (flip === 'auto' && pl.pts.length > 1) {
    const a = pl.pts[0], b = pl.pts[pl.pts.length - 1];
    rev = b[0] < a[0];
  }
  let d = rev ? pl.len - start : start;
  chars.forEach((c, i) => {
    const w = widths[i];
    const mid = rev ? d - (w - tracking) / 2 : d + (w - tracking) / 2;
    const p = along(pl, mid);
    const ang = p.a + (rev ? Math.PI : 0);
    const st = perGlyph ? perGlyph(i, chars.length) : { a: 1, s: 1, dy: 0 };
    if (st.a > 0.001 && c !== ' ') {
      g.save();
      g.translate(p.x, p.y);
      g.rotate(ang);
      g.translate(0, st.dy || 0);
      g.scale(st.s ?? 1, st.s ?? 1);
      if (st.skew) g.transform(1, 0, st.skew, 1, 0, 0);
      g.globalAlpha = st.a;
      g.textAlign = 'center';
      g.textBaseline = 'alphabetic';
      const y = size * baseline;
      if (shadow) { g.shadowColor = shadow.color; g.shadowBlur = shadow.blur; g.shadowOffsetX = shadow.dx || 0; g.shadowOffsetY = shadow.dy || 0; }
      if (stroke && strokeW > 0) { g.lineJoin = 'round'; g.miterLimit = 2; g.strokeStyle = stroke; g.lineWidth = strokeW; g.strokeText(c, 0, y); g.shadowColor = 'transparent'; }
      g.fillStyle = st.grey != null && st.grey < 1 ? mixFill(fill, st.grey) : fill;
      g.fillText(c, 0, y);
      g.restore();
    }
    d += rev ? -w : w;
  });
  g.restore();
  return total;
}

function mixFill(fill, k) {                             // a fresh glyph starts grey and whitens
  if (!fill || fill[0] !== '#') return fill;
  const n = parseInt(fill.slice(1, 7), 16), r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
  const m = (v) => Math.round(110 + (v - 110) * k);
  return `rgb(${m(r)},${m(g)},${m(b)})`;
}

// an arc (circle segment) through 3 screen points, sampled as a polyline — for curved labels
export function arc3(a, b, c, n = 64) {
  const [x1, y1] = a, [x2, y2] = b, [x3, y3] = c;
  const D = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2));
  if (Math.abs(D) < 1e-6) return [a, c];
  const ux = ((x1 * x1 + y1 * y1) * (y2 - y3) + (x2 * x2 + y2 * y2) * (y3 - y1) + (x3 * x3 + y3 * y3) * (y1 - y2)) / D;
  const uy = ((x1 * x1 + y1 * y1) * (x3 - x2) + (x2 * x2 + y2 * y2) * (x1 - x3) + (x3 * x3 + y3 * y3) * (x2 - x1)) / D;
  const r = Math.hypot(x1 - ux, y1 - uy);
  let t1 = Math.atan2(y1 - uy, x1 - ux), t2 = Math.atan2(y2 - uy, x2 - ux), t3 = Math.atan2(y3 - uy, x3 - ux);
  // choose direction that passes through t2
  const norm = (t) => { while (t < 0) t += 2 * Math.PI; while (t >= 2 * Math.PI) t -= 2 * Math.PI; return t; };
  const ccw = norm(t2 - t1) < norm(t3 - t1);
  let span = ccw ? norm(t3 - t1) : -norm(t1 - t3);
  const out = [];
  for (let i = 0; i <= n; i++) {
    const t = t1 + span * (i / n);
    out.push([ux + r * Math.cos(t), uy + r * Math.sin(t)]);
  }
  return out;
}

// image drawn "cover" into a box
export function drawCover(g, img, x, y, w, h, focus = [0.5, 0.5]) {
  const iw = img.width, ih = img.height;
  const s = Math.max(w / iw, h / ih);
  const sw = w / s, sh = h / s;
  const sx = clamp((iw - sw) * focus[0], 0, iw - sw), sy = clamp((ih - sh) * focus[1], 0, ih - sh);
  g.drawImage(img, sx, sy, sw, sh, x, y, w, h);
}
