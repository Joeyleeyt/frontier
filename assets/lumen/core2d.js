/* LUMEN core2d.js — Canvas2D runtime core (engine v6, bible STYLE_2D §17.2).
 * Every frame is computed from t alone: window.renderFrame(t) (scene seconds). No per-frame ctx.filter blur
 * (26x slower on the GPU-less renderer, §16 #12): glows are cached radial sprites (draw.js).
 * SCENE = {id, dur, fps, genome:{...}, cam:[{t,x,y,z,r,e}], layers:[{d, t0, t1, space, z, p}], shutter:[[a,b,n]]} */
(function () {
  const L = (window.LUMEN = window.LUMEN || {});
  L.W = 1920; L.H = 1080;
  L.dev = L.dev || {};
  const cl = (L.clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v)));
  L.lerp = (a, b, k) => a + (b - a) * k;
  L.inv = (a, b, v) => (b === a ? 1 : cl((v - a) / (b - a)));
  // cubic-bezier easing (x1,y1,x2,y2) solved by Newton; the measured presets of §7.3
  function bez(x1, y1, x2, y2) {
    const A = (a, b) => 1 - 3 * b + 3 * a, B = (a, b) => 3 * b - 6 * a, C = (a) => 3 * a;
    const f = (t, a, b) => ((A(a, b) * t + B(a, b)) * t + C(a)) * t;
    const d = (t, a, b) => 3 * A(a, b) * t * t + 2 * B(a, b) * t + C(a);
    return (x) => {
      if (x <= 0) return 0; if (x >= 1) return 1;
      let t = x;
      for (let i = 0; i < 8; i++) { const s = d(t, x1, x2); if (Math.abs(s) < 1e-6) break; t -= (f(t, x1, x2) - x) / s; }
      return f(cl(t), y1, y2);
    };
  }
  L.E = {
    lin: (x) => cl(x),
    out: (x) => 1 - Math.pow(1 - cl(x), 3),           // easeOutCubic (slit open, decode drop)
    in: (x) => Math.pow(cl(x), 3),
    io: (x) => { x = cl(x); return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; },
    css: bez(0.20, 0, 0.25, 1),                        // pull-back reveal (y15 fit)
    tr: bez(0.50, 0, 0.35, 1),                         // transitional moves, peak ~2.2x avg (not cubic's 3x)
    soft: bez(0.33, 0, 0.67, 1),                       // drift with soft ends (1.27x peak/avg)
    back: (x) => { x = cl(x); const c = 1.70158; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); },
  };
  L.ease = (name) => L.E[name] || L.E.soft;
  // seeded random (mulberry32) — re-renders are identical
  L.rng = (seed) => { let a = (seed * 2654435761) >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; };
  L.hash = (s) => { let h = 2166136261; for (const c of String(s)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; };
  // colours
  L.rgb = (hex) => { const h = String(hex).replace("#", ""); const f = h.length === 3 ? h.split("").map((c) => c + c).join("") : h;
    return [parseInt(f.slice(0, 2), 16), parseInt(f.slice(2, 4), 16), parseInt(f.slice(4, 6), 16)]; };
  L.hex = (c) => "#" + c.map((v) => Math.round(cl(v, 0, 255)).toString(16).padStart(2, "0")).join("");
  L.mix = (a, b, k) => { const A = L.rgb(a), B = L.rgb(b); return L.hex(A.map((v, i) => v + (B[i] - v) * cl(k))); };
  L.rgba = (hex, a) => { const c = L.rgb(hex); return `rgba(${c[0]},${c[1]},${c[2]},${cl(a)})`; };
  L.shade = (hex, k) => (k < 0 ? L.mix(hex, "#000000", -k) : L.mix(hex, "#ffffff", k));
  // keyframe track: [{t, v, e}] -> value at t (v may be a number or an array)
  L.track = (keys, t, def) => {
    if (!keys || !keys.length) return def;
    if (t <= keys[0].t) return keys[0].v;
    for (let i = 1; i < keys.length; i++) {
      const a = keys[i - 1], b = keys[i];
      if (t <= b.t) { const k = L.ease(b.e || "soft")(L.inv(a.t, b.t, t));
        return Array.isArray(a.v) ? a.v.map((x, j) => L.lerp(x, b.v[j], k)) : L.lerp(a.v, b.v, k); }
    }
    return keys[keys.length - 1].v;
  };
  // camera: keys {t, x, y, z, r(deg), e}; identity = (960, 540, 1, 0)
  L.camAt = (keys, t) => {
    const ks = (keys && keys.length) ? keys : [{ t: 0, x: 960, y: 540, z: 1, r: 0 }];
    const g = (n, d) => L.track(ks.map((k) => ({ t: k.t, v: k[n] === undefined ? d : k[n], e: k.e })), t, d);
    return { x: g("x", 960), y: g("y", 540), z: g("z", 1), r: g("r", 0) };
  };
  L.applyCam = (ctx, c, par = 1) => {
    ctx.translate(960, 540); ctx.scale(Math.pow(c.z, par), Math.pow(c.z, par)); ctx.rotate((c.r * Math.PI) / 180 * par);
    ctx.translate(-960 - (c.x - 960) * par, -540 - (c.y - 540) * par);
  };
  // a layer's own entrance/exit: 0..1 in, 1 while on, 1..0 out
  L.life = (t, l, inS = 0.2, outS = 0.15) => {
    const a = l.t0 === undefined ? -1e9 : l.t0, b = l.t1 === undefined ? 1e9 : l.t1;
    return Math.min(L.inv(a, a + inS, t), 1 - L.inv(b - outS, b, t));
  };
})();
