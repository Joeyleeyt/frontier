// TERRA camera rig (owner: camtext). state {lon, lat, span_km, pitch, bearing, fov, tz} -> PerspectiveCamera.
// span_km = visible width at the target; pitch 0 = straight down (2D map camera, camera.md), up to ~55 for the 3D
// terrain camera (fov 32); bearing = map roll in degrees ("roll" in timelines; + = screen-up turns east, the map turns
// counter-clockwise on screen). Labels/stickers never inherit it (billboards).
//
// Camera entries (one active at a time, each starts from the exact state where the previous one was at its t):
//   - legacy timeline.shots [{t, camera, move:{type:'cut'|'ease'|'pan'|'flyTo'|'push'|'orbit', dur, ease}, drift, terrain}]
//   - timeline.tracks.camera [{t, move:'<name>', ...}]  and  beats [{t, device:'<name>', ...}] for the names in MOVES
//     (cam_reposition, cam_big_pullback, cam_slow_push, cam_whip, cam_hop, cam_dutch_roll, cam_hold, tr_cloud_opener,
//      tr_crash_zoom_skin, tr_terrain_plunge, tr_timetravel_ring (its pull-out), tr_flash_wash (only with `to`/`zoom`)).
//   Additive layers on top: idle drift (#01, always on), kicks (#07 cam_punch_kick), shakes, drift locks (#09).
// Target of an entry: `to` {lon, lat, span_km, roll|bearing, pitch} (absolute) and/or relative helpers
//   zoom (magnification factor, 2 = twice as close), roll_by (deg), pan [fx, fy] (frame widths, screen axes, + = right/up).
// All maths is a pure function of t (memoised start states only depend on the timeline).
import * as THREE from 'three';
import { ll2w, w2ll, unitsPerKm, ease, clamp, lerp, noise1, deg, WORLD, makeRnd, hashSeed, EASE } from './util.js';

export const DEFAULT_STATE = { lon: 0, lat: 20, span_km: 8000, pitch: 0, bearing: 0, fov: 32, tz: 0 };

// ---- measured easings (camera.md §2), registered into util.EASE so every device can use them by name ----
// soft ease-out: velocity ramps 0 -> peak over the first `a` of the move, then decays like (1-u)^(k-1)
export function softOut(x, k = 2, a = 0.15) {
  x = clamp(x); const vmax = 1 / (a / 2 + (1 - a) / k);
  if (x < a) return vmax * x * x / (2 * a);
  const u = (x - a) / (1 - a);
  return vmax * a / 2 + vmax * (1 - a) / k * (1 - Math.pow(1 - u, k));
}
// whip: expo-in until the split s (largest step in the first third), long expo-out tail
export function whipEase(x, s = 0.3) {
  x = clamp(x); if (x <= 0) return 0; if (x >= 1) return 1;
  const ei = v => Math.pow(2, 10 * v - 10), eo = v => 1 - Math.pow(2, -10 * v);
  const r = x < s ? s * ei(x / s) : s + (1 - s) * eo((x - s) / (1 - s));
  return clamp((r - s * Math.pow(2, -10)) / (1 - s * Math.pow(2, -10)));
}
// numerically integrated velocity profile -> normalised progress table (for measured, non-Penner curves)
function profile(vfun, n = 400) {
  const c = new Float64Array(n + 1); let acc = 0;
  for (let i = 1; i <= n; i++) { acc += (vfun((i - 0.5) / n)) / n; c[i] = acc; }
  for (let i = 0; i <= n; i++) c[i] /= acc;
  return x => { x = clamp(x) * n; const i = Math.min(n - 1, Math.floor(x)), f = x - i; return c[i] + (c[i + 1] - c[i]) * f; };
}
// crash zoom (ref 2.80-3.95, per-frame log-zoom velocity / peak): broad rise, peak at 0.48, fast drop, long tail
const CRASH_V = [[0, .075], [.087, .21], [.174, .39], [.26, .6], [.348, .87], [.48, 1], [.61, .43], [.7, .275], [.83, .125], [1, .033]];
export const crashEase = profile(x => { for (let i = 1; i < CRASH_V.length; i++) if (x <= CRASH_V[i][0]) { const [x0, v0] = CRASH_V[i - 1], [x1, v1] = CRASH_V[i]; return v0 + (v1 - v0) * (x - x0) / (x1 - x0); } return .033; });
// dutch roll (#161, ref 363.4-365.8): slow start, fastest at 0.67-0.92, hard-ish stop
export const dutchEase = profile(x => (x < 0.86 ? Math.pow(x / 0.86, 1.6) : Math.max(0, 1 - (x - 0.86) / 0.14)));
// linear with smoothstep velocity ramps over the first ri / last ro of the move (no velocity step at either end)
const G = u => u * u * u - u * u * u * u / 2;                // integral of smoothstep, G(1) = 0.5
export function linSoft(x, ri = 0.15, ro = 0.1) {
  x = clamp(x); ri = Math.max(1e-4, ri); ro = Math.max(1e-4, ro);
  const A = 1 - 0.5 * ri - 0.5 * ro;
  const s = ri * G(Math.min(x, ri) / ri) + Math.max(0, Math.min(x, 1 - ro) - ri) + (x > 1 - ro ? ro * (0.5 - G((1 - x) / ro)) : 0);
  return s / A;
}
// plunge dive (ref 4.1-5.3, frame diff 7 -> 31 at 0.8 s -> 13 at 1.17 s): sine ramp to the peak at 40 %, plateau, then a
// cos^2 deceleration over the last 38 % (~0.45 s) INTO the hold's own creep + orbit (which ramp in meanwhile)
export const diveEase = profile(x => (x < 0.4 ? Math.pow(Math.sin(Math.PI / 2 * x / 0.4), 2) : x < 0.62 ? 1 : Math.pow(Math.cos(Math.PI / 2 * (x - 0.62) / 0.38), 2)));
Object.assign(EASE, {
  softOutQuad: x => softOut(x, 2, 0.15), softOutCubic: x => softOut(x, 3, 0.15), softOutQuart: x => softOut(x, 4, 0.05),
  reposition: x => softOut(x, 2, 0.15), settle: x => softOut(x, 4, 0.08), pullback: x => softOut(x, 4, 0.04),
  whip: x => whipEase(x), crash: crashEase, dutch: dutchEase, outPow25: x => 1 - Math.pow(1 - clamp(x), 2.5),
  linSoft: x => linSoft(x, 0.15, 0.1), dive: diveEase,
});

// state <-> world (x, y, w = visible width in world units)
export const toW = s => { const p = ll2w(s.lon, s.lat); return { x: p.x, y: p.y, w: s.span_km * unitsPerKm(s.lat) }; };
export function fromW(x, y, w) { const ll = w2ll(x, y); return { lon: ll.lon, lat: ll.lat, span_km: w / unitsPerKm(ll.lat) }; }
const angLerp = (a, b, p) => { const d = ((b - a) % 360 + 540) % 360 - 180; return a + d * p; };
const angDiff = (a, b) => ((b - a) % 360 + 540) % 360 - 180;
const wrapNear = (A, B) => { if (Math.abs(B.x - A.x) > WORLD / 2) B.x += B.x > A.x ? -WORLD : WORLD; return B; };
// pan progress that keeps the zoom anchored (log zoom + linear centre = a fixed point on screen moves straight)
const anchorK = (wa, wb, w, p) => (Math.abs(wb - wa) / Math.max(wa, wb) > 1e-3 ? (w - wa) / (wb - wa) : p);

// van Wijk & Nuij 2003 smooth zoom + pan (same maths as d3.interpolateZoom), rho = sqrt(2)
export function vanWijk(a, b, rho = Math.SQRT2) {
  const r2 = rho * rho, r4 = r2 * r2;
  const ux0 = a.x, uy0 = a.y, w0 = a.w, ux1 = b.x, uy1 = b.y, w1 = b.w;
  const dx = ux1 - ux0, dy = uy1 - uy0, d2 = dx * dx + dy * dy;
  if (d2 < 1e-12) {
    const S = Math.log(w1 / w0) / rho;
    return p => ({ x: ux0 + p * dx, y: uy0 + p * dy, w: w0 * Math.exp(rho * p * S) });
  }
  const d1 = Math.sqrt(d2);
  const b0 = (w1 * w1 - w0 * w0 + r4 * d2) / (2 * w0 * r2 * d1), b1 = (w1 * w1 - w0 * w0 - r4 * d2) / (2 * w1 * r2 * d1);
  const r0 = Math.log(Math.sqrt(b0 * b0 + 1) - b0), r1 = Math.log(Math.sqrt(b1 * b1 + 1) - b1);
  const S = (r1 - r0) / rho;
  return p => {
    const s = p * S, c0 = Math.cosh(r0), u = w0 / (r2 * d1) * (c0 * Math.tanh(rho * s + r0) - Math.sinh(r0));
    return { x: ux0 + u * dx, y: uy0 + u * dy, w: w0 * c0 / Math.cosh(rho * s + r0) };
  };
}

// legacy shot interpolation (p already eased 0..1)
export function interp(a, b, p, type = 'ease') {
  const o = {}, A = toW(a), B = wrapNear(A, toW(b));
  if (type === 'flyTo') Object.assign(o, (q => fromW(q.x, q.y, q.w))(vanWijk(A, B)(p)));
  else {
    const w = A.w * Math.pow(B.w / A.w, p), k = anchorK(A.w, B.w, w, p);
    Object.assign(o, fromW(lerp(A.x, B.x, type === 'pan' ? p : k), lerp(A.y, B.y, type === 'pan' ? p : k), w));
  }
  o.pitch = lerp(a.pitch, b.pitch, p); o.bearing = angLerp(a.bearing, b.bearing, p);
  o.fov = lerp(a.fov, b.fov, p); o.tz = lerp(a.tz || 0, b.tz || 0, p);
  return o;
}

// separate progress per channel: pz (log zoom), pp (pan, anchored to the zoom), pr (roll), pt (pitch)
export function blend(a, b, pz, pp = pz, pr = pp, pt = pz) {
  const A = toW(a), B = wrapNear(A, toW(b));
  const w = A.w * Math.pow(B.w / A.w, pz), wp = A.w * Math.pow(B.w / A.w, pp), k = anchorK(A.w, B.w, wp, pp);
  const o = fromW(lerp(A.x, B.x, k), lerp(A.y, B.y, k), w);
  o.pitch = lerp(a.pitch, b.pitch, pt); o.bearing = angLerp(a.bearing, b.bearing, pr);
  o.fov = lerp(a.fov, b.fov, pt); o.tz = lerp(a.tz || 0, b.tz || 0, pt);
  return o;
}

// apply a state to a PerspectiveCamera; returns {x,y,z target, d distance}
export function applyState(cam, s, aspect, targetZ = 0) {
  const T = ll2w(s.lon, s.lat), tz = targetZ;
  const spanU = s.span_km * unitsPerKm(s.lat);
  const vf = s.fov * deg, hf = 2 * Math.atan(Math.tan(vf / 2) * aspect);
  const d = spanU / 2 / Math.tan(hf / 2);
  const b = s.bearing * deg, p = clamp(s.pitch, 0, 89) * deg;
  const fx = Math.sin(b), fy = Math.cos(b);
  cam.fov = s.fov; cam.aspect = aspect;
  cam.near = d * 0.02; cam.far = d * 60;
  cam.position.set(T.x - fx * d * Math.sin(p), T.y - fy * d * Math.sin(p), tz + d * Math.cos(p));
  cam.up.set(fx * Math.cos(p), fy * Math.cos(p), Math.sin(p));
  cam.lookAt(T.x, T.y, tz);
  cam.updateProjectionMatrix(); cam.updateMatrixWorld(true);
  return { x: T.x, y: T.y, z: tz, d, spanU };
}

// screen-axis pan helper: shift a state by (fx, fy) frame widths along the screen axes (+x right, +y up)
export function panScreen(s, fx, fy) {
  const W0 = toW(s), b = s.bearing * deg;
  const ex = [Math.cos(b), -Math.sin(b)], ey = [Math.sin(b), Math.cos(b)];   // screen right / up in world axes
  const q = fromW(W0.x + (ex[0] * fx + ey[0] * fy) * W0.w, W0.y + (ex[1] * fx + ey[1] * fy) * W0.w, W0.w);
  return Object.assign({}, s, { lon: q.lon, lat: q.lat });
}

// ---- move library (DEVICE_LIBRARY §C/§T; durations + easings measured in camera.md) ----
const sine = x => -(Math.cos(Math.PI * clamp(x)) - 1) / 2;
const bellEase = profile(x => Math.exp(-Math.pow((x - 0.42) / 0.22, 2)));          // time-travel pull-out, peak at 42 %
const windupEase = x => (x < 0.235 ? 0.11 * sine(x / 0.235) : x < 0.353 ? 0.11 - 0.12 * sine((x - 0.235) / 0.118)
  : -0.01 + 1.01 * softOut((x - 0.353) / 0.647, 3, 0.1));                           // M9 365.1: creep, back out, push
function lz(a, b, p) { return Math.exp(lerp(Math.log(a), Math.log(b), p)); }
export const MOVES = {
  cut: { dur: () => 0, at: (a, b) => Object.assign({}, b) },
  hold: { dur: () => 0, at: (a, b) => Object.assign({}, b) },
  cam_hold: { dur: () => 0, at: (a, b) => Object.assign({}, b) },
  cam_idle_drift: { dur: () => 0, at: (a, b) => Object.assign({}, b) },
  // #02 workhorse: zoom softOutQuad (50 % at 0.33, peak v at 15 %), pan/roll settle on a longer outQuart tail
  cam_reposition: {
    dur: e => e.dur ?? 1.0, tail: e => e.tail ?? clamp(0.8 * (e.dur ?? 1), 0.5, 1.0),
    at(a, b, tau, e) {
      const d = this.dur(e), pz = ease(e.ease || 'reposition', tau / d), pp = ease(e.ease_pan || 'settle', tau / (d + this.tail(e)));
      return blend(a, b, pz, pp, pp, pz);
    },
  },
  // #03 context reveal: one outQuart curve (50 % at 0.16) drives zoom + pan + roll; default x0.3 in 3 s
  cam_big_pullback: { dur: e => e.dur ?? 3.0, zoom: 0.3, at(a, b, tau, e) { const p = ease(e.ease || 'pullback', tau / this.dur(e)); return blend(a, b, p); } },
  // #04 creep: linear / inOutSine, optional 2-stage wind-up (creep +11 %, back -12 %, main push). 'linear' (default) has
  // soft velocity ramps (ref 1.2-1.7: the push ramps in over ~0.5 s, never a velocity step - fix-camtext):
  // ramp:[in_s, out_s] (default [0.35, 0.25], capped at 25 % / 20 % of dur), ramp:false = the old hard linear
  cam_slow_push: {
    dur: e => e.dur ?? 2.0, zoom: 1.3,
    at(a, b, tau, e) {
      const d = this.dur(e), x = tau / d, ez = e.ease || 'linear', r = e.ramp === false ? null : (e.ramp || [0.35, 0.25]);
      const p = e.windup ? windupEase(clamp(x)) : ez === 'linear' && r ? linSoft(x, Math.min(0.25, r[0] / d), Math.min(0.2, r[1] / d)) : ease(ez, x);
      return blend(a, b, p, clamp(p), clamp(p), clamp(p));
    },
  },
  // #05 whip: 0.12 s opposite move (x0.93), expo-in to the split at 30 %, long expo-out; defocus = device cam_whip
  cam_whip: {
    dur: e => e.dur ?? 1.0, zoom: 2.5,
    at(a, b, tau, e) {
      const d = this.dur(e), ta = e.anticipation ?? 0.12, L = e.anticipation_amt ?? 0.07;
      const pm = tau < ta ? 0 : whipEase((tau - ta) / Math.max(0.05, d - ta), e.split ?? 0.3);
      const s = blend(a, b, pm);
      const sg = b.span_km < a.span_km ? 1 : -1, bump = tau < 2 * ta ? Math.pow(Math.sin(Math.PI * tau / (2 * ta)), 2) : 0;
      s.span_km *= Math.exp(sg * L * bump);
      return s;
    },
  },
  // #06 hop: zoom out (30 % of the time, sine) far enough to see both ends, zoom in softOutCubic; ONE inOut pan
  cam_hop: {
    dur: e => e.dur ?? 2.2,
    at(a, b, tau, e) {
      const x = clamp(tau / this.dur(e)), A = toW(a), B = wrapNear(A, toW(b)), f = e.split ?? 0.3;
      const dist = Math.hypot(B.x - A.x, B.y - A.y), wmin = Math.max(A.w / (e.out ?? 0.8), B.w, dist / 0.6);
      const lw = x < f ? lerp(Math.log(A.w), Math.log(wmin), sine(x / f)) : lerp(Math.log(wmin), Math.log(B.w), softOut((x - f) / (1 - f), 3, 0.22));
      const p = sine(x), o = fromW(lerp(A.x, B.x, p), lerp(A.y, B.y, p), Math.exp(lw));
      o.pitch = lerp(a.pitch, b.pitch, p); o.bearing = angLerp(a.bearing, b.bearing, p); o.fov = lerp(a.fov, b.fov, p); o.tz = lerp(a.tz || 0, b.tz || 0, p);
      return o;
    },
  },
  // #161 dutch roll: -14.4 deg + x1.12 over 2.4 s, slow start, hard-ish stop
  cam_dutch_roll: { dur: e => e.dur ?? 2.4, zoom: 1.12, roll_by: -14.4, at(a, b, tau, e) { const p = ease(e.ease || 'dutch', tau / this.dur(e)); return blend(a, b, p); } },
  // T1 cloud opener: the map is static (< 0.1 % scale) while the clouds pass; idle drift ramps in under the haze
  // (from 0.5 s) so the map is already moving when it comes clean at 0.93 (ref 0.7-1.1: -3 %/s, -2.5 deg/s; no freeze)
  tr_cloud_opener: { dur: () => 0, noCarry: true, driftDelay: e => (e.drift_delay ?? 0.5), at: (a, b) => Object.assign({}, b) },
  // T2 crash zoom: x5.5 measured (ref 2.80-3.95, see LOG), 1.15 s, peaky velocity at 48 %, +2 deg roll
  tr_crash_zoom_skin: { dur: e => e.dur ?? 1.15, zoom: 5.5, roll_by: 2, at(a, b, tau, e) { const p = ease(e.ease || 'crash', tau / this.dur(e)); return blend(a, b, p); } },
  // T4 kit pull-out: x0.30 in 0.8 s, fastest at 42 %, then settles x0.9 more until 1.7 s
  tr_timetravel_ring: {
    dur: e => e.pull_dur ?? 0.8, tail: e => 1.9 * (e.pull_dur ?? 0.8), zoom: 0.3, delay: e => e.pull_delay ?? 0.23, cameraIf: e => e.pull !== false,
    at(a, b, tau, e) {
      const d = this.dur(e), set = e.settle ?? 0.9;
      const A = toW(a), lwB = Math.log(toW(b).w), lwM = Math.log(A.w) + (lwB - Math.log(A.w)) * 0.92;
      const p1 = bellEase(clamp(tau / d)), p2 = softOut(clamp((tau - d * 0.6) / (2.1 * d)), 2, 0.3);
      const s = blend(a, b, p1);
      const lw = lerp(Math.log(A.w), lwM, p1) + (lwB - lwM) * p2;
      return Object.assign(s, fromW(toW(s).x, toW(s).y, Math.exp(lw)), { pitch: s.pitch, bearing: s.bearing, fov: s.fov, tz: s.tz });
    },
  },
  // T6 flash-wash: camera part only when the beat asks for one (usually a zoom-out riding through the flash)
  tr_flash_wash: { dur: e => e.dur ?? 2.6, zoom: 1, cameraIf: e => !!(e.to || e.zoom || e.pan), at(a, b, tau, e) { const p = ease(e.ease || 'pullback', tau / this.dur(e)); return blend(a, b, p); } },
};

// T3/T3b terrain plunge (#12, ref 4.10-6.95): dive x22 (log zoom, 1.2 s, diveEase: sine ramp, plateau, cos^2 braking over
// the last ~0.36 s) toward the target while pitching 0 -> 54 deg (inOutSine 0.8 s from +0.2 s) and yawing -14;
// displacement 0 -> exag follows the pitch (0 while top-down, so the 2D look is exact); HOLD keeps moving: orbit + creep
// (ref 5.3-5.8 measured by frame registration: ~-10 deg/s image rotation, +13 %/s zoom; the old -3 deg/s / x1.04 froze it)
// that ramp IN over the dive's braking (hold_in s) and OUT over the start of the rise (hold_out s) - the velocity never
// steps (fix-camtext: the old dive stopped dead, frame diff 39 -> 8.6 in 2 frames; ref 28 -> 13 over 0.25 s); RISE back
// (pitch inOutSine 0.67 s, zoom inOutCubic) to EXACTLY the 2D framing it left; 0.2 s breath, then idle drift resumes.
// orbit = deg/s, creep = zoom factor per 1.2 s of hold.
MOVES.tr_terrain_plunge = {
  P: e => Object.assign({ dive: 1.2, pitch: 54, pitch_delay: 0.2, pitch_dur: 0.8, yaw: -14, hold: 1.2, orbit: -8,
    creep: 1.14, hold_in: 0.42, hold_out: 0.3, rise: 0.85, rise_pitch: 0.67, rise_delay: 0.03, exag: 3, freeze: 0.2 }, e.plunge || {}, e),
  dur(e) { const p = this.P(e); return p.dive + p.hold + p.rise; },
  // 3D framing: `zoom` (dive factor) or `span_km` at the target (default 120 km = the reference's plunge, ~x22 from a
  // 2600 km region view); never zooms out
  w1(a, e) { const A = toW(a); if (e.zoom) return A.w / e.zoom; const T = e.target || e.at || a; return Math.min(A.w, (e.span_km ?? 120) * unitsPerKm(T.lat)); },
  driftDelay(e) { const p = this.P(e); return p.dive + p.hold + p.rise + p.freeze; },
  target: a => Object.assign({}, a),               // ends exactly where it started
  // seconds of full-rate hold motion accumulated by tau (smoothstep ramp in before t1, ramp out after t2)
  holdS(p, tau) {
    const t1 = p.dive, t2 = t1 + p.hold, hi = Math.max(1e-3, Math.min(p.hold_in, t1)), ho = Math.max(1e-3, Math.min(p.hold_out, p.rise));
    const u = clamp((tau - (t1 - hi)) / hi), v = clamp((tau - t2) / ho);
    return hi * G(u) + clamp(tau - t1, 0, t2 - t1) + ho * (v - G(v));
  },
  at(a, b, tau, e) {
    const p = this.P(e), T = e.target || e.at || { lon: a.lon, lat: a.lat };
    const A = toW(a), TT = wrapNear(A, ll2w(T.lon, T.lat)), w1 = this.w1(a, e);
    const t1 = p.dive, t2 = t1 + p.hold, t3 = t2 + p.rise;
    if (tau >= t3) { const o = fromW(A.x, A.y, A.w); return Object.assign(o, { pitch: a.pitch, bearing: a.bearing, fov: a.fov, tz: a.tz || 0 }); }
    const S = this.holdS(p, tau), c = Math.log(p.creep) / 1.2, u = diveEase(tau / t1);
    const lwH = Math.log(A.w) + (Math.log(w1) - Math.log(A.w)) * u - c * S, bH = a.bearing + p.yaw * u + p.orbit * S;
    let x = lerp(A.x, TT.x, u), y = lerp(A.y, TT.y, u), lw = lwH, bear = bH, pitch;
    if (tau <= t2) pitch = p.pitch * sine((tau - p.pitch_delay) / p.pitch_dur);
    else {
      const v = clamp((tau - t2) / p.rise), r = v < .5 ? 4 * v * v * v : 1 - Math.pow(-2 * v + 2, 3) / 2;
      lw = lerp(lwH, Math.log(A.w), r); x = lerp(TT.x, A.x, r); y = lerp(TT.y, A.y, r); bear = lerp(bH, a.bearing, r);
      pitch = p.pitch * (1 - sine((tau - t2 - p.rise_delay) / p.rise_pitch));
    }
    const o = fromW(x, y, Math.exp(lw));
    return Object.assign(o, { pitch, bearing: bear, fov: a.fov, tz: a.tz || 0 });
  },
  exag(e, tau, s, exag0) { const p = this.P(e); return lerp(exag0, p.exag, sine(clamp(s.pitch / p.pitch) * 1.15)); },
};
for (const [k, v] of Object.entries({ ease: 'eio3', pan: 'eio3', flyTo: 'eio3', push: 'eio3', orbit: 'eio3' }))
  MOVES[k] = { legacy: true, dur: e => e.dur ?? 1.0, at(a, b, tau, e) { return interp(a, b, ease(e.ease || v, tau / this.dur(e)), k === 'flyTo' ? 'flyTo' : k === 'pan' ? 'pan' : 'ease'); } };
// names of beats/devices that carry a camera part (core routes them to the rig)
export const CAMERA_DEVICES = new Set(Object.keys(MOVES).filter(k => /^(cam_|tr_)/.test(k)).concat(['cut', 'hold', 'cam_punch_kick', 'cam_counter_lock']));

// ---- the rig: entries + additive layers ----
const STATE_KEYS = ['lon', 'lat', 'span_km', 'pitch', 'fov', 'tz'];
const CARRY_T = 0.18;                                    // s, velocity carry-over time constant between entries
const DRIFT_IN = 0.4;                                    // s, idle drift velocity ramp-in time constant (was 0.6)
export class Rig {
  constructor(timeline) {
    this.timeline = timeline; this.seed = timeline.seed ?? 7;
    const beats = (timeline.beats || []).map((b, i) => Object.assign({ _i: i }, b));
    const tr = timeline.tracks || {}, cam = (tr.camera || []).map(c => Object.assign({}, c, { device: c.move || c.device }));
    const ent = [];
    for (const s of timeline.shots || []) {
      const m = Object.assign({ type: ent.length === 0 ? 'cut' : 'ease', dur: 1.0, ease: 'eio3' }, s.move || {});
      ent.push(Object.assign({}, s, { type: m.type, move: m, _legacy: true, dur: m.type === 'cut' ? 0 : m.dur, ease: m.ease, to: s.camera }));
    }
    this.kicks = []; this.locks = []; this.shakes = [];
    for (const b of beats.concat(cam)) {
      const name = b.device;
      if (name === 'cam_punch_kick') { this.kicks.push(b); continue; }
      if (name === 'cam_counter_lock') { this.locks.push({ t0: b.t, t1: b.t + (b.dur ?? 3), ramp: b.ramp ?? 0.2 }); continue; }
      const M = MOVES[name];
      if (!M || M.legacy || (M.cameraIf && !M.cameraIf(b))) continue;
      ent.push(Object.assign({}, b, { type: name, t: b.t + (M.delay ? M.delay(b) : 0) }));
    }
    ent.sort((a, b) => a.t - b.t);
    if (!ent.length) ent.push({ t: 0, type: 'cut', to: {} });
    if (ent[0].type !== 'cut' && !ent[0]._legacy) ent.unshift({ t: Math.min(0, ent[0].t), type: 'cut', to: ent[0].from || ent[0].to || ent[0].target || {} });
    this.shots = ent;                                     // core reads .t/.stage/.detail for the texture packs
    // idle drift floor raised (fix-camtext): ref quiet holds still roll 1.1-1.8 deg/s + zoom 0.2-1.9 %/s (frame registration
    // at 181.6-183.2, 101.0-101.7); the old 0.35 deg/s / 0.3 %/s minimum read as a frozen frame (diff 0.3 vs ref >= 0.8).
    // The sine wobble stays small (<= 0.7 deg/s) so it can never cancel the roll drift.
    this.idle = Object.assign({ zoom: [0.008, 0.014], roll: [1.1, 1.7], wobble: [0.25, 0.45], period: [4, 6], pan: [0.002, 0.005], home: 6 },
      tr.idle ? { zoom: tr.idle.zoom_pct_s != null ? [tr.idle.zoom_pct_s / 100 * 0.6, tr.idle.zoom_pct_s / 100 * 1.4] : undefined } : {});
    for (const k of Object.keys(this.idle)) if (this.idle[k] === undefined) delete this.idle[k];
    this.start = []; this.exagStart = []; this.targets = []; this.carry = [];
    const first = Object.assign({}, DEFAULT_STATE, this.resolveTo(DEFAULT_STATE, ent[0]));
    for (let i = 0; i < ent.length; i++) {
      this.start[i] = i === 0 ? first : this.evalEntry(i - 1, ent[i].t, true);
      this.carry[i] = i === 0 ? null : this.carryOf(i);
      this.exagStart[i] = i === 0 ? ((ent[0].terrain || {}).exag_from ?? (ent[0].terrain || {}).exag ?? 0) : this.evalExag(i - 1, ent[i].t);
      this.targets[i] = this.target(i);
    }
    this._cam = new THREE.PerspectiveCamera(32, 16 / 9, 0.01, 1e4);
  }
  // absolute `to` + relative helpers (zoom, roll_by, pan) on top of the start state a
  resolveTo(a, e) {
    const M = MOVES[e.type] || {}, to = e.to || e.camera || {}, b = Object.assign({}, a);
    for (const k of STATE_KEYS) if (to[k] != null) b[k] = to[k];
    if (to.bearing != null) b.bearing = to.bearing; else if (to.roll != null) b.bearing = to.roll;
    if (e.pan) Object.assign(b, panScreen(Object.assign({}, b, { span_km: a.span_km }), e.pan[0] || 0, e.pan[1] || 0), { span_km: b.span_km });
    const zoom = e.zoom ?? (to.span_km == null ? M.zoom : null);
    if (zoom) b.span_km = b.span_km / zoom;
    const rb = e.roll_by ?? ((to.roll ?? to.bearing) == null ? M.roll_by : null);
    if (rb) b.bearing = b.bearing + rb;
    return b;
  }
  target(i) {
    const e = this.shots[i], a = this.start[i], M = MOVES[e.type] || MOVES.cut;
    if (e._legacy) {
      const b = Object.assign({}, a, e.camera || {});
      if (e.type === 'push') b.span_km = a.span_km / (e.move.factor || 1.3);
      if (e.type === 'orbit') b.bearing = a.bearing + (e.move.deg ?? 20);
      return b;
    }
    return M.target ? M.target(a, e) : this.resolveTo(a, e);
  }
  shotIndex(t) { let k = 0; for (let i = 0; i < this.shots.length; i++) if (this.shots[i].t <= t) k = i; return k; }
  shotAt(t) { return this.shots[this.shotIndex(t)]; }
  moveOf(i) { const e = this.shots[i]; return e._legacy ? Object.assign({}, e.move, { dur: e.dur }) : { type: e.type, dur: (MOVES[e.type] || MOVES.cut).dur(e) }; }
  // idle drift parameters of entry i (#01): zoom +-0.3-0.9 %/s alternating, roll 0.35-0.9 deg/s pushed back toward
  // north when |roll| > 6 deg, + a slow sine wobble (0.5-0.9 deg, 4-6 s), + a faint pan; seeded per entry
  driftOf(i) {
    if (this._drift && this._drift[i]) return this._drift[i];
    this._drift = this._drift || [];
    const e = this.shots[i], M = MOVES[e.type] || {}, r = makeRnd(hashSeed(this.seed, 'drift:' + i)), c = Object.assign({}, this.idle);
    for (let k = 0; k <= i; k++) { const s = this.shots[k]; if (s.type === 'cam_idle_drift') Object.assign(c, s.idle || s); }
    let d = null;
    if (e.drift === false || c.off) d = null;
    else if (e._legacy && e.drift) d = Object.assign({ zoom: (i % 2 ? -1 : 1) * 0.006, roll: (i % 2 ? 1 : -1) * 0.7, pan: [0, 0] }, e.drift, { legacy: true });
    else if (e._legacy) d = { zoom: (i % 2 ? -1 : 1) * 0.006, roll: (i % 2 ? 1 : -1) * 0.7, pan: [0, 0], legacy: true };
    else {
      const R = v => (Array.isArray(v) ? r.range(v[0], v[1]) : (r(), +v));
      const bT = this.targets[i] ? angDiff(0, this.targets[i].bearing) : 0;
      // roll keeps the previous entry's direction and only turns back toward north past +-home deg; zoom alternates per
      // entry EXCEPT where the roll turns, so the two never reverse together - a joint reversal reads as a stop
      // (fix-camtext, opener 1.03-1.10)
      const prev = i > 0 ? this.driftOf(i - 1) : null, r0 = (prev && prev.rsign) || -1, z0 = (prev && prev.zsign) || (i % 2 ? 1 : -1);
      const rs = bT > c.home + 3 ? -1 : bT < -c.home - 3 ? 1 : r0;          // 3 deg hysteresis past `home`
      const zs = e.drift && e.drift.zoom != null ? Math.sign(e.drift.zoom) || 1 : (rs !== r0 ? z0 : -z0);
      d = { zoom: zs * R(c.zoom), roll: rs * R(c.roll), wob: R(c.wobble), per: R(c.period), ph: r() * 2 * Math.PI, pan: R(c.pan), pang: r() * 2 * Math.PI, rsign: rs, zsign: zs };
      if (e.drift) for (const k of ['zoom', 'roll']) if (e.drift[k] != null) d[k] = e.drift[k];
    }
    if (d) d.delay = e.drift_delay ?? (M.driftDelay ? M.driftDelay(e) : 0);
    return (this._drift[i] = d);
  }
  lockAt(u) {
    let L = 0;
    for (const k of this.locks) { const v = Math.min(clamp((u - k.t0) / k.ramp + 1), clamp((k.t1 - u) / k.ramp + 1)); L = Math.max(L, v); }
    return L;
  }
  // effective drift time: velocity eases in over 0.6 s, slows to 0 inside counter locks / breaths
  driftTime(t0, t) {
    const tau = t - t0; if (tau <= 0) return 0;
    const live = this.locks.some(k => k.t1 + k.ramp > t0 && k.t0 - k.ramp < t);
    if (!live) return tau - DRIFT_IN * (1 - Math.exp(-tau / DRIFT_IN));
    const n = Math.max(8, Math.ceil(tau * 60)), h = tau / n; let s = 0;
    for (let j = 0; j < n; j++) { const u = (j + 0.5) * h; s += (1 - Math.exp(-u / DRIFT_IN)) * (1 - this.lockAt(t0 + u)) * h; }
    return s;
  }
  applyDrift(i, t, s) {
    const d = this.driftOf(i); if (!d) return s;
    const te = this.driftTime(this.shots[i].t + d.delay, t); if (te <= 0) return s;
    s.span_km *= Math.exp(-d.zoom * te);
    if (d.legacy) {
      s.bearing += d.roll * te;
      if (d.pan && (d.pan[0] || d.pan[1])) { const W0 = toW(s), q = fromW(W0.x + d.pan[0] * W0.w * te, W0.y + d.pan[1] * W0.w * te, W0.w); s.lon = q.lon; s.lat = q.lat; }
      return s;
    }
    s.bearing += d.roll * te + d.wob * (Math.sin(2 * Math.PI * te / d.per + d.ph) - Math.sin(d.ph));
    if (d.pan) Object.assign(s, panScreen(s, Math.cos(d.pang) * d.pan * te, Math.sin(d.pang) * d.pan * te));
    return s;
  }
  evalEntry(i, t) {
    const e = this.shots[i], a = this.start[i], b = this.targets[i] ?? this.target(i), M = MOVES[e.type] || MOVES.cut;
    const tau = Math.max(0, t - e.t), dur = M.dur(e);
    let s = dur <= 0 || (tau >= dur && !M.driftDelay && !M.tail) ? Object.assign({}, b) : M.at(a, b, tau, e);
    if (tau >= dur && M.tail && tau >= dur + M.tail(e)) s = Object.assign({}, b);
    return this.applyCarry(i, t, this.applyDrift(i, t, s));
  }
  // C1 continuity between entries (Law 4, fix-camtext): an entry starts from the exact state of the previous one (C0) AND
  // inherits its velocity v (log zoom, pan, roll, pitch) as an additive v * tau * exp(-tau / CARRY_T) that dies out by
  // ~1 s, so an eased move never starts with a velocity step and drift / tails flow into the next move. It returns to
  // 0, so every target framing is still met exactly. Off for cuts, the opener, legacy shots and `carry: false` entries.
  carryOf(i) {
    const e = this.shots[i], M = MOVES[e.type] || {};
    if (e._legacy || e.type === 'cut' || M.noCarry || e.carry === false) return null;
    const h = 1 / 240, sa = this.evalEntry(i - 1, e.t - h), sb = this.start[i], A = toW(sa), B = wrapNear(A, toW(sb));
    const v = { x: (B.x - A.x) / h, y: (B.y - A.y) / h, lw: Math.log(B.w / A.w) / h, b: angDiff(sa.bearing, sb.bearing) / h, p: (sb.pitch - sa.pitch) / h };
    return Object.values(v).every(Number.isFinite) && Math.abs(v.lw) + Math.hypot(v.x, v.y) / A.w + Math.abs(v.b) * deg + Math.abs(v.p) * deg > 1e-5 ? v : null;
  }
  applyCarry(i, t, s) {
    const c = this.carry && this.carry[i], tau = t - this.shots[i].t;
    if (!c || tau <= 0 || tau > 10 * CARRY_T) return s;
    const k = tau * Math.exp(-tau / CARRY_T), W0 = toW(s), q = fromW(W0.x + c.x * k, W0.y + c.y * k, W0.w * Math.exp(c.lw * k));
    return Object.assign(s, q, { bearing: s.bearing + c.b * k, pitch: Math.max(0, s.pitch + c.p * k) });
  }
  evalExag(i, t) {
    const e = this.shots[i], M = MOVES[e.type] || {}, a = this.exagStart[i] ?? 0;
    if (M.exag) return M.exag(e, t - e.t, this.evalEntry(i, t), a);
    const tr = e.terrain || {}, b = tr.exag ?? a, m = this.moveOf(i);
    const dur = tr.dur ?? m.dur, ez = tr.ease ?? e.ease ?? 'eio3';
    const p = dur > 0 ? ease(ez, (t - e.t - (tr.delay || 0)) / dur) : 1;
    return lerp(a, b, p);
  }
  // #07 punch / kick: +7 % zoom toward the impact point in 0.1 s (outQuad), hold 0.6, back in 0.35 s (inOut)
  kickEnv(k, t) {
    const u = t - k.t, i = k.in ?? 0.1, h = k.hold ?? 0.6, o = k.out ?? 0.35;
    if (u <= 0) return 0; if (u < i) { const x = u / i; return 1 - (1 - x) * (1 - x); }
    if (u < i + h) return 1; if (u < i + h + o) { const x = (u - i - h) / o; return 1 - (x < .5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2); }
    return 0;
  }
  // full state at t (entry + drift + kicks + shakes)
  state(t) {
    const i = this.shotIndex(t), s = this.evalEntry(i, t);
    for (const k of this.kicks) {
      const env = this.kickEnv(k, t); if (env <= 0) continue;
      const z = 1 + (k.amount ?? k.amt ?? 0.07) * env;
      if (k.at) {
        const W0 = toW(s), P = wrapNear(W0, ll2w(k.at.lon, k.at.lat)), f = 1 - 1 / z;
        const q = fromW(W0.x + (P.x - W0.x) * f, W0.y + (P.y - W0.y) * f, W0.w); s.lon = q.lon; s.lat = q.lat;
      }
      s.span_km /= z; s.bearing += (k.roll ?? 0) * env;
    }
    const shakes = this.shakes.concat(this.shots.filter(x => x.shake).map(x => Object.assign({ t: x.t }, x.shake)));
    for (const k of shakes) {
      const u = (t - k.t) / (k.dur || 0.5); if (u < 0 || u > 1) continue;
      const env = Math.pow(1 - u, 2), f = k.freq || 18, amp = (k.amp ?? 0.01) * env;
      const W0 = toW(s), q = fromW(W0.x + noise1(t * f, 1) * amp * W0.w, W0.y + noise1(t * f, 2) * amp * W0.w, W0.w);
      s.lon = q.lon; s.lat = q.lat; s.bearing += noise1(t * f, 3) * (k.roll ?? 1.0) * env;
    }
    return s;
  }
  exag(t) { return this.evalExag(this.shotIndex(t), t); }
  // camera velocity around t: zoom (ln magnification / s, + = in), pan (frame widths / s), roll (deg / s), pitch (deg / s)
  motion(t, dt = 1 / 60) {
    const t0 = Math.max(Math.min(0, this.shots[0].t), t - dt / 2), t1 = t0 + dt;
    const a = this.state(t0), b = this.state(t1), A = toW(a), B = wrapNear(A, toW(b));
    const zoom = Math.log(a.span_km / b.span_km) / dt, pan = Math.hypot(B.x - A.x, B.y - A.y) / ((A.w + B.w) / 2) / dt;
    const roll = angDiff(a.bearing, b.bearing) / dt, pitch = (b.pitch - a.pitch) / dt;
    return { zoom, pan, roll, pitch, speed: Math.abs(zoom) + pan + Math.abs(roll) * deg * 0.6 };
  }
  // per-frame change (fraction of the frame) — render.py can give fast frames more SHUTTER sub-frames (> 0.017)
  speed(t, fps = 30) { return this.motion(t).speed / fps; }
  // logical 1920x1080 px of lon/lat under the camera state at time t (flat map; for screen-fixed effects)
  project(lon, lat, t, aspect = 16 / 9) {
    const s = typeof t === 'number' ? this.state(t) : t;
    applyState(this._cam, s, aspect, 0);
    const p = ll2w(lon, lat), v = new THREE.Vector3(p.x, p.y, 0).project(this._cam);
    return { x: (v.x + 1) / 2 * 1920, y: (1 - v.y) / 2 * 1080 };
  }
}

// ---- camera motion blur hook (post.js MOTION pass) ----
// flat (pitch ~0) states only: GL pixel (y up) at state s -> world -> GL pixel at state s0, as a Matrix3 (affine)
function pxToWorld(s, gx, gy, vw, vh) {
  const W0 = toW(s), b = s.bearing * deg, k = vw / 1920, u = (gx / k - 960) * W0.w / 1920, v = (gy / k - vh / k / 2) * W0.w / 1920;
  return { x: W0.x + Math.cos(b) * u + Math.sin(b) * v, y: W0.y - Math.sin(b) * u + Math.cos(b) * v };
}
function worldToPx(s, X, vw, vh) {
  const W0 = toW(s), b = s.bearing * deg, k = vw / 1920; let dx = X.x - W0.x; const dy = X.y - W0.y;
  if (Math.abs(dx) > WORLD / 2) dx -= Math.sign(dx) * WORLD;
  const u = dx * Math.cos(b) - dy * Math.sin(b), v = dx * Math.sin(b) + dy * Math.cos(b);
  return { x: k * (960 + u / W0.w * 1920), y: k * (vh / k / 2 + v / W0.w * 1920) };
}
export function screenAffine(sFrom, sTo, vw, vh) {
  const P = [[0, 0], [vw, 0], [0, vh]].map(([x, y]) => worldToPx(sTo, pxToWorld(sFrom, x, y, vw, vh), vw, vh));
  const a = (P[1].x - P[0].x) / vw, b = (P[2].x - P[0].x) / vh, c = (P[1].y - P[0].y) / vw, d = (P[2].y - P[0].y) / vh;
  return new THREE.Matrix3().set(a, b, P[0].x, c, d, P[0].y, 0, 0, 1);
}
// {a, b (Matrix3 at shutter open / close), lerp(k), len (max px travel)} or null (3D / still)
Rig.prototype.motionAffine = function (t, win, vw, vh) {
  const s0 = this.state(t), sa = this.state(Math.max(0, t - win / 2)), sb = this.state(t + win / 2);
  if (Math.max(s0.pitch, sa.pitch, sb.pitch) > 0.5) return null;
  const a = screenAffine(sa, s0, vw, vh), b = screenAffine(sb, s0, vw, vh);
  let len = 0;
  for (const [x, y] of [[0, 0], [vw, 0], [0, vh], [vw, vh], [vw / 2, vh / 2]]) {
    const pa = new THREE.Vector3(x, y, 1).applyMatrix3(a), pb = new THREE.Vector3(x, y, 1).applyMatrix3(b);
    len = Math.max(len, Math.hypot(pa.x - pb.x, pa.y - pb.y));
  }
  const ea = a.elements, eb = b.elements;
  return { a, b, len, lerp: k => { const m = new THREE.Matrix3(); for (let i = 0; i < 9; i++) m.elements[i] = ea[i] + (eb[i] - ea[i]) * k; return m; } };
};
