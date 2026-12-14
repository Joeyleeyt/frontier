// TERRA util — easing (the kits.py set + named eases for timelines), seeded rnd, math, Web Mercator.
// Everything here is pure and deterministic.

export const WORLD = 1000;                       // world plane = WORLD x WORLD units (Web Mercator square)
export const EARTH_C = 40075016.686;             // equatorial circumference (m)
export const MAX_LAT = 85.0511287798;

export const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
export const lerp = (a, b, p) => a + (b - a) * p;
export const seg = (t, a, b) => clamp((t - a) / Math.max(1e-6, b - a));     // 0..1 progress of t in [a,b]
export const deg = Math.PI / 180;

// ---- easing (kits.py names first, identical formulas) ----
export const eo5 = x => 1 - Math.pow(1 - x, 5);
export const eo3 = x => 1 - Math.pow(1 - x, 3);
export const eio3 = x => x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
export const ei3 = x => x * x * x;
export const eback = x => { const c = 1.6; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };
export const ebounce = p => {
  const n = 7.5625, d = 2.75;
  if (p < 1 / d) return n * p * p;
  if (p < 2 / d) return n * (p -= 1.5 / d) * p + .75;
  if (p < 2.5 / d) return n * (p -= 2.25 / d) * p + .9375;
  return n * (p -= 2.625 / d) * p + .984375;
};
export const smoothstep = (a, b, x) => { const y = clamp((x - a) / (b - a)); return y * y * (3 - 2 * y); };
export const sstep = x => { x = clamp(x); return x * x * (3 - 2 * x); };
export const eo4 = x => 1 - Math.pow(1 - x, 4);
export const eio2 = x => x < .5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2;
export const eio4 = x => x < .5 ? 8 * x * x * x * x : 1 - Math.pow(-2 * x + 2, 4) / 2;
export const eiosine = x => -(Math.cos(Math.PI * x) - 1) / 2;
export const eiexpo = x => x <= 0 ? 0 : x >= 1 ? 1 : x < .5 ? Math.pow(2, 20 * x - 10) / 2 : (2 - Math.pow(2, -20 * x + 10)) / 2;
export const eoexpo = x => x >= 1 ? 1 : 1 - Math.pow(2, -10 * x);
export const eiexp = x => x <= 0 ? 0 : Math.pow(2, 10 * x - 10);
export const eoback = (x, c = 1.70158) => 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2);
export const eelastic = x => x <= 0 ? 0 : x >= 1 ? 1 : Math.pow(2, -10 * x) * Math.sin((x * 10 - .75) * (2 * Math.PI) / 3) + 1;
// pop with overshoot then settle: 0 -> peak (1+over) at ~60 % -> 1
export const epop = (x, over = 0.18) => { x = clamp(x); return x < .6 ? eo3(x / .6) * (1 + over) : 1 + over * (1 - eio3((x - .6) / .4)); };

export const EASE = {
  linear: x => x, eo3, eo5, eio3, ei3, eback, ebounce, eo4, eio2, eio4, epop,
  smooth: sstep, smoothstep: sstep, sine: eiosine, inOutSine: eiosine,
  inOutCubic: eio3, outCubic: eo3, inCubic: ei3, outQuint: eo5, outQuart: eo4, inOutQuart: eio4, inOutQuad: eio2,
  outBack: eoback, back: eback, bounce: ebounce, outBounce: ebounce, elastic: eelastic, outElastic: eelastic,
  inOutExpo: eiexpo, outExpo: eoexpo, inExpo: eiexp,
};
export function ease(name, x) {
  const f = typeof name === 'function' ? name : (EASE[name] || EASE.eio3);
  return f(clamp(x));
}

// ---- seeded rnd (same LCG as kits.py) + helpers ----
export function makeRnd(seed = 7) {
  let s = (seed >>> 0) || 7;
  const r = () => { s = (s * 1664525 + 1013904223) % 4294967296; return s / 4294967296; };
  r.range = (a, b) => a + (b - a) * r();
  r.int = (a, b) => Math.floor(a + (b - a + 1) * r());
  r.pick = arr => arr[Math.floor(r() * arr.length) % arr.length];
  r.sign = () => (r() < .5 ? -1 : 1);
  return r;
}
// stable hash of (seed, string) -> 32-bit, for per-device seeds that do not depend on device order
export function hashSeed(seed, str) {
  let h = (2166136261 ^ (seed >>> 0)) >>> 0;
  for (const ch of String(str)) { h ^= ch.charCodeAt(0); h = Math.imul(h, 16777619) >>> 0; }
  return h >>> 0;
}
// deterministic 1-D value noise in [-1,1] (for shake / drift wobble)
export function noise1(x, seed = 0) {
  const i = Math.floor(x), f = x - i;
  const h = n => { let v = Math.sin((n + seed * 131.7) * 127.1) * 43758.5453; return (v - Math.floor(v)) * 2 - 1; };
  const u = f * f * (3 - 2 * f);
  return h(i) * (1 - u) + h(i + 1) * u;
}

// ---- Web Mercator: X east, Y north, both 0..WORLD ----
export const mercY = lat => {
  const p = clamp(lat, -MAX_LAT, MAX_LAT) * deg;
  return 0.5 + Math.log(Math.tan(Math.PI / 4 + p / 2)) / (2 * Math.PI);
};
export const latFromMercY = y => (2 * Math.atan(Math.exp((y - 0.5) * 2 * Math.PI)) - Math.PI / 2) / deg;
export function ll2w(lon, lat) { return { x: (lon + 180) / 360 * WORLD, y: mercY(lat) * WORLD }; }
export function w2ll(x, y) { return { lon: x / WORLD * 360 - 180, lat: latFromMercY(y / WORLD) }; }
// world units per metre on the ground at latitude lat (Mercator scale factor 1/cos(lat))
export const unitsPerMetre = lat => WORLD / (EARTH_C * Math.cos(clamp(lat, -MAX_LAT, MAX_LAT) * deg));
export const unitsPerKm = lat => unitsPerMetre(lat) * 1000;

// ---- colours: '#rrggbb' | [r,g,b] (0..1 or 0..255) | named -> [r,g,b] 0..1 ----
const NAMED = {
  white: '#ffffff', black: '#000000', gold: '#ebc41b', yellow: '#ebc41b', red: '#f3290a', orange: '#f08a24',
  green: '#4caf50', blue: '#3b82f6', cream: '#f3e3b5', brown: '#6b4a2e', darkbrown: '#5a3e26', grey: '#8a8a8a',
};
export function rgb(c, fallback = [1, 1, 1]) {
  if (c == null) return fallback.slice();
  if (Array.isArray(c)) { const m = Math.max(...c.slice(0, 3)); return c.slice(0, 3).map(v => m > 1 ? v / 255 : v); }
  let s = String(c).trim().toLowerCase();
  if (NAMED[s]) s = NAMED[s];
  if (s[0] === '#') {
    if (s.length === 4) s = '#' + s[1] + s[1] + s[2] + s[2] + s[3] + s[3];
    const n = parseInt(s.slice(1, 7), 16);
    return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255];
  }
  const m = s.match(/rgba?\(([^)]+)\)/);
  if (m) return m[1].split(',').slice(0, 3).map(v => parseFloat(v) / 255);
  return fallback.slice();
}
export const css = (c, a = 1) => { const [r, g, b] = rgb(c); return `rgba(${Math.round(r * 255)},${Math.round(g * 255)},${Math.round(b * 255)},${a})`; };
