// MERIDIAN camera: Web Mercator, state {mx, my, z, rot, ox, oy}.
//   mx, my  normalised Mercator (0..1, y down), z = slippy-map zoom (fractional), rot = degrees (+ = clockwise),
//   ox, oy  where the target sits on screen (px from the screen centre), so a move can "frame" a place off-centre.
// A track is the start state + moves; every move starts from wherever the previous one left the camera.
import { ease, lerp, clamp } from './ease.js';

export const TILE = 256;
const MAXLAT = 85.05112878;

export function mercX(lon) { return (lon + 180) / 360; }
export function mercY(lat) {
  const l = Math.max(-MAXLAT, Math.min(MAXLAT, lat)) * Math.PI / 180;
  return (1 - Math.log(Math.tan(Math.PI / 4 + l / 2)) / Math.PI) / 2;
}
export function lonOf(mx) { return mx * 360 - 180; }
export function latOf(my) { return Math.atan(Math.sinh(Math.PI * (1 - 2 * my))) * 180 / Math.PI; }

// kilometres per screen pixel at a latitude for zoom z
export function kmPerPx(lat, z) { return 40075.016686 * Math.cos(lat * Math.PI / 180) / (TILE * 2 ** z); }
// the zoom that shows `km` across `px` screen pixels at latitude lat
export function zoomForKm(km, lat, px = 1920) { return Math.log2(40075.016686 * Math.cos(lat * Math.PI / 180) * px / (km * TILE)); }

export function stateOf(k, W = 1920) {
  const lat = k.lat ?? 0, lon = k.lon ?? 0;
  const z = k.zoom ?? (k.km ? zoomForKm(k.km, lat, W) : 3);
  return { mx: mercX(lon), my: mercY(lat), z, rot: k.rot ?? 0, ox: k.ox ?? 0, oy: k.oy ?? 0 };
}

// van Wijk & Nuij "optimal" zoom-and-pan (as in Mapbox flyTo); u = 0..1 path parameter -> {mx, my, z}
function flyPath(a, b, W, rho = 1.42) {
  const scale = 2 ** (b.z - a.z);
  const w0 = W, w1 = W / scale;
  const dxp = (b.mx - a.mx) * TILE * 2 ** a.z, dyp = (b.my - a.my) * TILE * 2 ** a.z;   // px at the start zoom
  const u1 = Math.hypot(dxp, dyp);
  const rho2 = rho * rho;
  if (u1 < 1e-6) {
    // pure zoom: straight in log space
    return { S: Math.abs(Math.log(w1 / w0)) / rho, at: (s01) => ({ f: s01, z: lerp(a.z, b.z, s01) }) };
  }
  const r = (i) => {
    const bb = (w1 * w1 - w0 * w0 + (i ? -1 : 1) * rho2 * rho2 * u1 * u1) / (2 * (i ? w1 : w0) * rho2 * u1);
    return Math.log(Math.sqrt(bb * bb + 1) - bb);
  };
  const r0 = r(0), r1 = r(1);
  const S = (r1 - r0) / rho;
  const at = (s01) => {
    const s = s01 * S;
    const w = Math.cosh(r0) / Math.cosh(r0 + rho * s);
    const u = w0 * ((Math.cosh(r0) * Math.tanh(r0 + rho * s) - Math.sinh(r0)) / rho2) / u1;
    return { f: clamp(u, 0, 1), z: a.z + Math.log2(1 / w) };
  };
  return { S, at };
}

export class Track {
  // spec = {start: {lon, lat, zoom|km, rot, ox, oy}, moves: [{t, dur, type: ease|fly|cut|drift|shake, ...target, ease}]}
  // A move is cut short by the next move's start; the next one starts from wherever the camera was (no jumps).
  constructor(spec, W = 1920, H = 1080) {
    this.W = W; this.H = H;
    this.start = stateOf(spec.start || { lon: 0, lat: 20, zoom: 1.6 }, W);
    const all = (spec.moves || []).map((m) => ({ ...m })).sort((p, q) => p.t - q.t);
    this.shakes = all.filter((m) => m.type === 'shake');
    this.moves = all.filter((m) => m.type !== 'shake');
    let cur = this.start;
    this.moves.forEach((m, i) => {
      m.dur = m.type === 'cut' ? 0 : m.type === 'drift' ? (m.dur ?? 1e9) : Math.max(1e-3, m.dur ?? 1.5);
      m.from = cur;
      m.to = m.type === 'drift' ? null : this._fillTo(cur, m);
      const nxt = this.moves[i + 1];
      m.until = nxt ? Math.min(nxt.t, m.t + (m.type === 'drift' ? 1e9 : m.dur)) : Infinity;
      cur = nxt ? this._eval(m, nxt.t) : cur;
    });
  }

  _fillTo(cur, m) {
    const to = stateOf({ ...m, lon: m.lon ?? 0, lat: m.lat ?? 0 }, this.W);
    if (m.lon === undefined && m.lat === undefined) { to.mx = cur.mx; to.my = cur.my; }
    if (m.km !== undefined && m.zoom === undefined) to.z = zoomForKm(m.km, m.lat ?? latOf(cur.my), this.W);
    if (m.zoom === undefined && m.km === undefined) to.z = cur.z + (m.dz || 0);
    if (m.rot === undefined) to.rot = cur.rot + (m.drot || 0);
    if (m.ox === undefined) to.ox = cur.ox;
    if (m.oy === undefined) to.oy = cur.oy;
    return to;
  }

  _eval(m, t) {
    const a = m.from;
    if (m.type === 'cut') return { ...m.to };
    if (m.type === 'drift') {
      // slow continuous push/pan with a trapezoid speed profile: eases in over `in` s and, when another move follows,
      // eases out over `out` s before it, so the next leg never starts from a moving camera (no hitch)
      const vin = m.in ?? 0.8;
      const T = Math.min(m.dur ?? 1e9, (m.until ?? Infinity) - m.t);
      const vout = Number.isFinite(T) ? Math.min(m.out ?? 0.8, Math.max(0, T - vin)) : 0;
      const x = Math.max(0, Math.min(t - m.t, Number.isFinite(T) ? T : t - m.t));
      const flat = Number.isFinite(T) ? Math.max(0, T - vin - vout) : Infinity;
      let r;
      if (x < vin) r = (x * x) / (2 * vin);
      else if (x < vin + flat) r = vin / 2 + (x - vin);
      else { const y = x - vin - flat; r = vin / 2 + flat + y - (vout > 0 ? (y * y) / (2 * vout) : 0); }
      const z = a.z + (m.dz_per_s ?? 0.03) * r;
      const k = TILE * 2 ** a.z;
      return { mx: a.mx + (m.dx_px_per_s ?? 0) * r / k, my: a.my + (m.dy_px_per_s ?? 0) * r / k, z,
               rot: a.rot + (m.drot_per_s ?? 0) * r, ox: a.ox, oy: a.oy };
    }
    const b = m.to;
    const p = clamp((t - m.t) / m.dur);
    const e = ease(m.ease || (m.type === 'fly' ? 'easy' : 'cam'), p);
    if (m.type === 'fly') {
      const P = flyPath(a, b, this.W, m.rho ?? 1.42);
      const q = P.at(e);
      return { mx: lerp(a.mx, b.mx, q.f), my: lerp(a.my, b.my, q.f), z: q.z, rot: lerp(a.rot, b.rot, e), ox: lerp(a.ox, b.ox, e), oy: lerp(a.oy, b.oy, e) };
    }
    // 'ease': zoom in log space with its own curve, pan with the move curve
    const ez = ease(m.ease_zoom || m.ease || 'cam', p);
    return { mx: lerp(a.mx, b.mx, e), my: lerp(a.my, b.my, e), z: lerp(a.z, b.z, ez), rot: lerp(a.rot, b.rot, e), ox: lerp(a.ox, b.ox, e), oy: lerp(a.oy, b.oy, e) };
  }

  at(t) {
    let s = this.start;
    for (const m of this.moves) {
      if (t < m.t) break;
      s = this._eval(m, Math.min(t, m.until));
    }
    s = { ...s };
    for (const m of this.shakes) {
      const d = m.dur ?? 0.4;
      if (t < m.t || t > m.t + d) continue;
      const p = (t - m.t) / d, amp = (m.px ?? 6) * (1 - p) * (1 - p);
      s.ox += amp * Math.sin((t - m.t) * 71.3); s.oy += amp * Math.cos((t - m.t) * 53.7);
    }
    return s;
  }
}

// projection for one camera state: lon/lat -> screen px
export function projector(s, W = 1920, H = 1080) {
  const k = TILE * 2 ** s.z;
  const c = Math.cos(s.rot * Math.PI / 180), sn = Math.sin(s.rot * Math.PI / 180);
  const cx = W / 2 + s.ox, cy = H / 2 + s.oy;
  const fromMerc = (mx, my) => {
    let dx = mx - s.mx;
    if (dx > 0.5) dx -= 1; else if (dx < -0.5) dx += 1;   // nearest world copy
    const x = dx * k, y = (my - s.my) * k;
    return [cx + x * c - y * sn, cy + x * sn + y * c];
  };
  const P = (lon, lat) => fromMerc(mercX(lon), mercY(lat));
  P.merc = fromMerc;
  P.k = k; P.s = s; P.W = W; P.H = H;
  P.inv = (x, y) => {               // screen -> lon/lat
    const dx = x - cx, dy = y - cy;
    const ux = dx * c + dy * sn, uy = -dx * sn + dy * c;
    return [lonOf(s.mx + ux / k), latOf(s.my + uy / k)];
  };
  P.pxPerKm = (lat) => 1 / kmPerPx(lat, s.z);
  return P;
}
