// logointro/js/kit.js — what every variant shares: brand colours, the camera on the logo, plates with a brand gradient
// map, the channel-name title, and small timing helpers. Loaded after glsl.js, before the variants.
"use strict";
window.LIK = (() => {
  const U8 = (h) => { h = String(h || "#ffffff").replace("#", ""); return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16) / 255); };
  const lin = (h) => U8(h).map(v => Math.pow(v, 2.2));
  const clamp01 = (x) => Math.min(1, Math.max(0, x));
  const L = (a, b, x) => clamp01((x - a) / (b - a));
  const eOut = (x) => 1 - Math.pow(1 - clamp01(x), 3);
  const eIO = (x) => { x = clamp01(x); return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
  const eOutExpo = (x) => { x = clamp01(x); return x >= 1 ? 1 : 1 - Math.pow(2, -10 * x); };

  // GLSL shared by the variants (fragment and vertex)
  const COMMON = `
  uniform float uT, uL, uScale, uRot; uniform vec2 uC, uShake;
  uniform vec3 cGround, cAccent, cAccent2, cGlow, cInk, cMain;
  uniform sampler2D uPlateA, uPlateB, uTitle; uniform float uHasA, uHasB, uMapA, uMapB, uTitleA, uTitleOn, uTitleH, uTitleY;
  vec2 toLogo(vec2 s){ return rot(uRot)*(s-uC-uShake)/(uL*uScale); }
  vec2 fromLogo(vec2 p){ return uC+uShake+rot(-uRot)*(p*uL*uScale); }
  vec3 ramp(float x){
    vec3 a=cGround*0.6, b=mix(cGround,cAccent2,0.65), c=cAccent, d=cGlow;
    return x<0.33? mix(a,b,x/0.33) : x<0.7? mix(b,c,(x-0.33)/0.37) : mix(c,d,(x-0.7)/0.3);
  }
  vec3 plate(sampler2D tex, vec2 s, float zoom, vec2 pan, float t, float mapAmt){
    vec2 uv=vec2(s.x*(9./16.), s.y)/zoom+0.5+pan;
    uv+=vec2(fbm2(uv*2.5+vec2(t*0.05,0.),3), fbm2(uv*2.5+vec2(5.2,t*0.04),3))*0.0035;
    vec3 c=toLin(texture(tex,uv).rgb);
    return mix(c, ramp(sqrt(sat(luma(c))))*0.9, mapAmt);
  }
  // the channel-name title under the mark (logo heights: height uTitleH, centre at uTitleY below the logo centre)
  vec4 titleAt(vec2 p){
    vec2 q=(p-vec2(0.,uTitleY))/uTitleH;
    vec2 uv=vec2(q.x/uTitleA+0.5, q.y+0.5);
    vec4 c=texture(uTitle,clamp(uv,0.,1.));
    return c*inBox(uv)*uTitleOn;
  }
  `;
  const SCR = `vec2 scr(){ return (gl_FragCoord.xy-0.5*uRes)/uRes.y; }\n`;

  function brand(api) {
    const B = api.S.brand || {}, M = api.M;
    const c = { cGround: lin(B.ground || "#0c0a10"), cAccent: lin(B.accent || "#ff3c5a"), cAccent2: lin(B.accent2 || "#5a3cff"),
      cGlow: lin(B.glow || "#ffd6e0"), cInk: lin(B.ink || "#ffffff"), cMain: lin(M.main || "#ffffff") };
    return c;
  }
  // logo height on screen (screen heights), the title's layout, and the mark's centre
  function layout(api, opts) {
    const M = api.M, P = api.S.params || {};
    const titleOn = (P.title_on !== undefined ? P.title_on : M.title_on) && api.T.title ? 1 : 0;
    const maxW = (opts && opts.maxW) || 0.46, maxH = (opts && opts.maxH) || (titleOn ? 0.36 : 0.33);
    const Lh = P.logo_h || Math.min(maxH, maxW * (16 / 9) / M.aspect);
    const titleH = 0.135 * (1 / Math.max(0.6, Math.min(1, Lh / 0.36)));         // in logo heights
    const ta = M.title_aspect || 10;
    const titleHfit = Math.min(titleH, (1.7 * Math.max(1, M.aspect)) / ta);     // never wider than ~1.7 logo widths
    return { L: Lh, C: [0, titleOn ? 0.045 : 0.012], titleOn, titleH: titleHfit, titleY: -0.5 - 0.30 - titleHfit * 0.5, titleA: ta };
  }
  function uniforms(api, lay, extra) {
    const T = api.T;
    return Object.assign({ uL: lay.L, uC: lay.C, uScale: 1, uRot: 0, uShake: [0, 0],
      uPlateA: T.plate_a || T.logo, uPlateB: T.plate_b || T.logo, uHasA: T.plate_a ? 1 : 0, uHasB: T.plate_b ? 1 : 0,
      uMapA: 0, uMapB: 0, uTitle: T.title || T.logo, uTitleA: lay.titleA, uTitleOn: lay.titleOn, uTitleH: lay.titleH,
      uTitleY: lay.titleY }, extra || {});
  }
  const shake = (t, k) => [k * (0.0014 * Math.sin(t * 2.3) + 0.0007 * Math.sin(t * 5.1)), k * (0.0010 * Math.cos(t * 1.9) + 0.0006 * Math.sin(t * 4.3))];
  return { lin, U8, clamp01, L, eOut, eIO, eOutExpo, COMMON, SCR, brand, layout, uniforms, shake };
})();
