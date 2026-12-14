// MERIDIAN easing library. Everything is a pure function of t in [0,1].
export const clamp = (x, a = 0, b = 1) => (x < a ? a : x > b ? b : x);
export const lerp = (a, b, t) => a + (b - a) * t;
export const smooth = (t) => { t = clamp(t); return t * t * (3 - 2 * t); };
export const smoother = (t) => { t = clamp(t); return t * t * t * (t * (t * 6 - 15) + 10); };

// cubic-bezier(x1,y1,x2,y2) like CSS / After Effects speed graphs, solved by Newton + bisection
export function bezier(x1, y1, x2, y2) {
  const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
  const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
  const sx = (t) => ((ax * t + bx) * t + cx) * t;
  const sy = (t) => ((ay * t + by) * t + cy) * t;
  const dx = (t) => (3 * ax * t + 2 * bx) * t + cx;
  return (x) => {
    x = clamp(x);
    let t = x;
    for (let i = 0; i < 8; i++) {
      const e = sx(t) - x, d = dx(t);
      if (Math.abs(e) < 1e-6) return sy(t);
      if (Math.abs(d) < 1e-6) break;
      t -= e / d;
    }
    let lo = 0, hi = 1; t = x;
    for (let i = 0; i < 40; i++) {
      const v = sx(t);
      if (Math.abs(v - x) < 1e-6) break;
      if (v < x) lo = t; else hi = t;
      t = (lo + hi) / 2;
    }
    return sy(t);
  };
}

const B = {
  // After Effects "Easy Ease" (33 % influence both sides) and its one-sided variants
  easy: bezier(0.333, 0, 0.667, 1),
  easyIn: bezier(0.333, 0, 1, 1),
  easyOut: bezier(0, 0, 0.667, 1),
  // the reference's camera legs: symmetric ease-in-out, peak speed ~1.8x the average (seg1 B1: cubic-bezier(.40,0,.60,1))
  cam: bezier(0.40, 0, 0.60, 1),
  camOut: bezier(0.2, 0, 0.1, 1),
  // a dive onto a country (seg3 B1.3 L3): short start ramp, long landing, peak speed 1.62x the mean at 26 %
  dive: bezier(0.168, 0, 0.499, 1),
  snap: bezier(0.1, 0.9, 0.2, 1),
};

export const E = {
  linear: (t) => clamp(t),
  inQuad: (t) => clamp(t) ** 2,
  outQuad: (t) => { t = clamp(t); return 1 - (1 - t) ** 2; },
  inOutQuad: (t) => { t = clamp(t); return t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2; },
  inCubic: (t) => clamp(t) ** 3,
  outCubic: (t) => { t = clamp(t); return 1 - (1 - t) ** 3; },
  inOutCubic: (t) => { t = clamp(t); return t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2; },
  outQuart: (t) => { t = clamp(t); return 1 - (1 - t) ** 4; },
  inOutQuart: (t) => { t = clamp(t); return t < 0.5 ? 8 * t ** 4 : 1 - (-2 * t + 2) ** 4 / 2; },
  outQuint: (t) => { t = clamp(t); return 1 - (1 - t) ** 5; },
  outExpo: (t) => { t = clamp(t); return t >= 1 ? 1 : 1 - 2 ** (-10 * t); },
  inOutExpo: (t) => { t = clamp(t); if (t <= 0) return 0; if (t >= 1) return 1; return t < 0.5 ? 2 ** (20 * t - 10) / 2 : (2 - 2 ** (-20 * t + 10)) / 2; },
  inOutSine: (t) => -(Math.cos(Math.PI * clamp(t)) - 1) / 2,
  // back = overshoot then settle (s = overshoot amount, 1.70158 = 10 %)
  outBack: (t, s = 1.70158) => { t = clamp(t) - 1; return t * t * ((s + 1) * t + s) + 1; },
  // a damped spring settle: k = frequency, d = damping (pop-ins)
  spring: (t, k = 3.2, d = 5.5) => { t = clamp(t); return 1 - Math.exp(-d * t) * Math.cos(k * Math.PI * t); },
  smooth, smoother,
  ...B,
};

export function ease(name, t) {
  if (typeof name === 'function') return name(t);
  if (Array.isArray(name)) return bezier(...name)(t);
  const f = E[name || 'easy'] || E.easy;
  return f(t);
}

// a 0..1 envelope: in over [t0, t0+inDur], hold, out over [t1-outDur, t1]
export function env(t, t0, inDur, t1, outDur, eIn = 'easyOut', eOut = 'easyIn') {
  if (t < t0) return 0;
  if (inDur > 0 && t < t0 + inDur) return ease(eIn, (t - t0) / inDur);
  if (t1 == null || t1 === undefined) return 1;
  if (t >= t1) return 0;
  if (outDur > 0 && t > t1 - outDur) return 1 - ease(eOut, (t - (t1 - outDur)) / outDur);
  return 1;
}

// seeded RNG (mulberry32) — the engine never touches Math.random
export function rng(seed) {
  let a = (seed >>> 0) || 1;
  return () => {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
