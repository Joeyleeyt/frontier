// TERRA lib/sticker.js — screen-space billboard primitives for stickers, characters, rings, clouds, sparkles
// (DEVICE_LIBRARY 58-63, 65, 70, 98, 99, 115, 122; STYLE_BIBLE §11, §5e, §5f). Owner: chars builder.
//
// Everything is drawn as ONE quad mesh per layer with a tiny vertex shader that places it in LOGICAL SCREEN PX
// (1920x1080, y down) — the anchor comes from ctx.project(lon, lat) every frame, so billboards stay upright when the
// map rolls/tilts, shadows keep an exact screen offset (+3,+5 px), and squash/rotation pivots are exact. The quads
// live in ctx.scene (renderOrder above the map, depthTest off), so the post pass (vignette, mood) grades them like
// the reference. Textures are PREMULTIPLIED (clean white rims under mip filtering); blending ONE, 1-srcA.
//   Quad      — textured quad: art, glass ghost (uGlass), flat colour tint (uColor/uColorAmt), solid colour from
//               alpha (shadows / glows, mode 1), blur via mip bias (slam ghost frame).
//   Shape     — analytic SDF quad: ring (+ dashes / disc fill / ellipse flatten), spokes (dash bursts), rays, star.
//   Sticker   — body + shadow (+ blob shadow inside 3D, + smoke wisps) from a library icon or any image; ENTRY / EXIT.
//   helpers   — anchors, zoom law, exit-with-next-camera-move, registry (lookAt by beat id), canvas tools.
import * as THREE from 'three';

export const W = 1920, H = 1080, FPS = 30;
export const ASSETS = ctx => (ctx.timeline && ctx.timeline.terra_assets) || '~/Desktop/Frontier/terra/assets';
export const iconUrl = (ctx, slug, kind = 'outline') => `${ASSETS(ctx)}/icons/${kind === 'cut' ? 'cut/' + slug : slug + (kind === 'outline' ? '_outline' : '')}.png`;
// layers (renderOrder): map -10 · cloud shadows 60 · stickers/characters 300 + 2*spawn_t (later spawns on top) ·
// clouds 5000 · top rings 5500 · sparkles 6000
export const ORDER = { cloudShadow: 60, sticker: 300, cloud: 5000, top: 5500, sparkle: 6000 };
export const orderAt = (t, k = 0) => ORDER.sticker + 2 * Math.max(0, t) + k * 0.001;

const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
export const lerp = (a, b, p) => a + (b - a) * p;
export const seg = (t, a, b) => !(t >= a) ? 0 : t >= b ? 1 : (t - a) / Math.max(1e-6, b - a);   // safe for a = Infinity

// ---------------------------------------------------------------------------------------------------------------
// shaders
const VERT = /* glsl */`
uniform vec2 uPos, uSize, uPivot; uniform float uRot;
out vec2 vUv; out vec2 vP;
void main(){
  vUv = uv;
  vec2 p = (vec2(uv.x, 1. - uv.y) - uPivot) * uSize;          // px, y down, relative to the pivot
  vP = (vec2(uv.x, 1. - uv.y) - .5) * uSize;                   // px from the quad centre (unrotated) for SDFs
  float c = cos(uRot), s = sin(uRot);                          // uRot > 0 = clockwise on screen
  p = vec2(c * p.x - s * p.y, s * p.x + c * p.y);
  vec2 q = uPos + p;
  gl_Position = vec4(q.x / ${W / 2}. - 1., 1. - q.y / ${H / 2}., 0., 1.);
}`;
const FRAG_TEX = /* glsl */`
precision highp float;
uniform sampler2D uTex; uniform float uAlpha, uBias, uGlass, uMode, uColorAmt; uniform vec3 uColor; uniform vec4 uUv;
in vec2 vUv; in vec2 vP; out vec4 fragOut;
void main(){
  vec2 uv = mix(uUv.xy, uUv.zw, vUv);
  vec4 c = texture(uTex, uv, uBias);                           // premultiplied
  if (uMode > .5) { fragOut = vec4(uColor, 1.) * (c.a * uAlpha); return; }
  vec3 s = c.a > 1e-4 ? c.rgb / c.a : vec3(0.);
  float l = dot(s, vec3(.299, .587, .114));
  vec3 glass = mix(vec3(.66, .74, .82), vec3(.97, .99, 1.), smoothstep(.05, .85, l));   // pale blue-white glass
  s = mix(s, glass, uGlass);
  s = mix(s, uColor * (.62 + .55 * l), uColorAmt);            // flat colour that keeps the art's shading
  fragOut = vec4(s * c.a, c.a) * uAlpha;
}`;
// kinds: 0 ring (dashes, fill, flatten) · 1 spokes (dash burst) · 2 rays (soft wedges) · 3 four-point star · 4 capsule
const FRAG_SDF = /* glsl */`
precision highp float;
uniform float uKind, uR, uW, uGlow, uGlowA, uFlat, uAlpha, uFill, uN, uDuty, uPhase, uLen, uSpin, uSoft;
uniform vec3 uCol;
in vec2 vUv; in vec2 vP; out vec4 fragOut;
const float PI = 3.14159265;
void main(){
  vec2 p = vP; p.y /= uFlat;
  float cs = cos(uSpin), sn = sin(uSpin); p = vec2(cs * p.x + sn * p.y, -sn * p.x + cs * p.y);
  float d = length(p), ang = atan(p.y, p.x), a = 0.;
  if (uKind < .5) {                                            // ring
    float e = abs(d - uR) - uW * .5;
    float core = 1. - smoothstep(-uSoft, uSoft, e);
    float glow = uGlow > 0. ? exp(-max(e, 0.) / uGlow * 2.2) * uGlowA : 0.;
    a = max(core, glow);
    a = max(a, uFill * (1. - smoothstep(uR - 1., uR + 1., d)));
    if (uN > 0.) { float f = fract(ang / (2. * PI) * uN + uPhase); a *= smoothstep(0., .04, f) * (1. - smoothstep(uDuty - .04, uDuty, f)); }
  } else if (uKind < 1.5) {                                    // spokes: N capsules from r=uR to uR+uLen, width uW
    float st = 2. * PI / uN, k = floor((ang + PI) / st + uPhase);
    float aa = (k + .5 - uPhase) * st - PI;
    vec2 q = vec2(cos(aa) * p.x + sin(aa) * p.y, -sin(aa) * p.x + cos(aa) * p.y);
    float x = clamp(q.x, uR, uR + uLen);
    float e = length(vec2(q.x - x, q.y)) - uW * .5;
    a = max(1. - smoothstep(-uSoft, uSoft, e), uGlow > 0. ? exp(-max(e, 0.) / uGlow * 2.2) * uGlowA : 0.);
  } else if (uKind < 2.5) {                                    // rays: N soft wedges fading to uR
    float f = fract(ang / (2. * PI) * uN + uPhase);
    float w = smoothstep(0., uSoft, f) * (1. - smoothstep(uDuty - uSoft, uDuty, f));
    a = w * (1. - smoothstep(uR * .25, uR, d)) * smoothstep(uLen, uLen + 6., d);
  } else if (uKind > 3.5) {                                    // capsule along x from -uR to -uR + 2 uR uLen (draw-on)
    float x = clamp(p.x, -uR, -uR + 2. * uR * uLen);
    float e = length(vec2(p.x - x, p.y)) - uW * .5;
    a = (uLen > 0. ? 1. : 0.) * max(1. - smoothstep(-uSoft, uSoft, e), uGlow > 0. ? exp(-max(e, 0.) / uGlow * 2.2) * uGlowA : 0.);
  } else {                                                     // 4-point star (sparkle / glint)
    float q = pow(abs(p.x) / uR, .55) + pow(abs(p.y) / uR, .55);       // concave 4-point star (ref 9.6 sparkles)
    float fw = max(fwidth(q), 1e-3);
    a = clamp(1. - smoothstep(1. - fw, 1. + fw, q) + exp(-d / (uR * .3)) * uGlowA * .7, 0., 1.);
  }
  fragOut = vec4(uCol, 1.) * (a * uAlpha);
}`;

// ---------------------------------------------------------------------------------------------------------------
// quads
const GEO = new THREE.PlaneGeometry(1, 1);
function blendPremul(m) {
  m.transparent = true; m.depthTest = false; m.depthWrite = false; m.premultipliedAlpha = true;
  m.blending = THREE.CustomBlending; m.blendEquation = THREE.AddEquation;
  m.blendSrc = THREE.OneFactor; m.blendDst = THREE.OneMinusSrcAlphaFactor;
  m.blendSrcAlpha = THREE.OneFactor; m.blendDstAlpha = THREE.OneMinusSrcAlphaFactor;
  return m;
}
class QuadBase {
  constructor(ctx, mat, order) {
    this.ctx = ctx; this.mat = mat; this.U = mat.uniforms;
    this.mesh = new THREE.Mesh(GEO, mat); this.mesh.frustumCulled = false; this.mesh.renderOrder = order; this.mesh.visible = false;
    ctx.scene.add(this.mesh);
  }
  get order() { return this.mesh.renderOrder; }
  set order(v) { this.mesh.renderOrder = v; }
  hide() { this.mesh.visible = false; }
  // o: {x, y (px of the pivot), w, h (px), pivot:[px,py] (0..1 of the quad, y down; default centre), rot (deg, cw), alpha}
  place(o) {
    const U = this.U, a = o.alpha ?? 1;
    if (!(a > 0.002) || !(o.w > 0.05) || !(o.h > 0.05) || !isFinite(o.x) || !isFinite(o.y)) { this.mesh.visible = false; return false; }
    this.mesh.visible = true;
    U.uPos.value.set(o.x, o.y); U.uSize.value.set(o.w, o.h);
    const pv = o.pivot || [0.5, 0.5]; U.uPivot.value.set(pv[0], pv[1]);
    U.uRot.value = (o.rot || 0) * Math.PI / 180; U.uAlpha.value = a;
    return true;
  }
  dispose() { this.ctx.scene.remove(this.mesh); this.mat.dispose(); }
}
const baseU = () => ({ uPos: { value: new THREE.Vector2() }, uSize: { value: new THREE.Vector2(1, 1) }, uPivot: { value: new THREE.Vector2(.5, .5) },
  uRot: { value: 0 }, uAlpha: { value: 1 } });

// textured quad. opts: {solid: colour → draw the texture's alpha in that colour (shadow / glow), flipX}
export class Quad extends QuadBase {
  constructor(ctx, tex, order, opts = {}) {
    const U = Object.assign(baseU(), {
      uTex: { value: tex }, uBias: { value: 0 }, uGlass: { value: 0 }, uMode: { value: opts.solid ? 1 : 0 },
      uColor: { value: new THREE.Color(...rgb01(opts.solid || '#000000')) }, uColorAmt: { value: 0 },
      uUv: { value: new THREE.Vector4(opts.flipX ? 1 : 0, 0, opts.flipX ? 0 : 1, 1) } });
    super(ctx, blendPremul(new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader: VERT, fragmentShader: FRAG_TEX, uniforms: U })), order);
  }
  setTex(tex) { this.U.uTex.value = tex; }
  // extra o fields: bias (mip blur), glass 0..1, color + colorAmt (tint) / color for solid mode, flipX
  place(o) {
    if (!super.place(o)) return false;
    const U = this.U;
    U.uBias.value = o.bias || 0; U.uGlass.value = o.glass || 0; U.uColorAmt.value = o.colorAmt || 0;
    if (o.color) U.uColor.value.setRGB(...rgb01(o.color));
    if (o.flipX != null) U.uUv.value.set(o.flipX ? 1 : 0, 0, o.flipX ? 0 : 1, 1);
    return true;
  }
}

// analytic SDF quad (rings, dash bursts, rays, star). place(o) with o = {x, y, kind, r, w, glow, glowA, flat, fill,
// n, duty, phase, len, spin (deg), soft, color, alpha}; the quad is sized from r/len/glow automatically.
export class Shape extends QuadBase {
  constructor(ctx, order) {
    const U = Object.assign(baseU(), {
      uKind: { value: 0 }, uR: { value: 10 }, uW: { value: 4 }, uGlow: { value: 0 }, uGlowA: { value: .5 }, uFlat: { value: 1 },
      uFill: { value: 0 }, uN: { value: 0 }, uDuty: { value: .6 }, uPhase: { value: 0 }, uLen: { value: 0 }, uSpin: { value: 0 },
      uSoft: { value: .8 }, uCol: { value: new THREE.Color(1, 1, 1) } });
    super(ctx, blendPremul(new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader: VERT, fragmentShader: FRAG_SDF, uniforms: U })), order);
  }
  place(o) {
    const kind = { ring: 0, spokes: 1, rays: 2, star: 3, seg: 4 }[o.kind ?? 'ring'] ?? (+o.kind || 0);
    const r = o.r ?? 10, w = o.w ?? 4, glow = o.glow ?? 0, len = o.len ?? 0, flat = o.flat ?? 1;
    const ext = (kind === 1 ? r + len + w : kind === 3 ? r : r + w) + glow * 2.5 + 3;   // seg: r = half length, len = drawn 0..1
    const ok = super.place({ x: o.x, y: o.y, w: 2 * ext, h: 2 * ext * flat, rot: kind === 3 ? (o.spin || 0) : 0, alpha: o.alpha });
    if (!ok) return false;
    const U = this.U;
    U.uKind.value = kind; U.uR.value = r; U.uW.value = w; U.uGlow.value = glow; U.uGlowA.value = o.glowA ?? .55; U.uFlat.value = flat;
    U.uFill.value = o.fill || 0; U.uN.value = o.n || 0; U.uDuty.value = o.duty ?? .6; U.uPhase.value = o.phase || 0; U.uLen.value = len;
    U.uSpin.value = kind === 3 ? 0 : (o.spin || 0) * Math.PI / 180; U.uSoft.value = o.soft ?? (kind === 2 ? .08 : .8);
    U.uCol.value.setRGB(...rgb01(o.color || '#ffffff'));
    return true;
  }
}

export function rgb01(c) {
  if (Array.isArray(c)) return c.map(v => v > 1 ? v / 255 : v);
  let s = String(c).trim();
  if (s[0] === '#') { if (s.length === 4) s = '#' + s[1] + s[1] + s[2] + s[2] + s[3] + s[3]; const n = parseInt(s.slice(1, 7), 16); return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255]; }
  const m = s.match(/rgba?\(([^)]+)\)/); if (m) return m[1].split(',').slice(0, 3).map(v => parseFloat(v) / 255);
  return [1, 1, 1];
}

// ---------------------------------------------------------------------------------------------------------------
// canvas + texture tools (all run once at create time)
export function canvas(w, h) { const c = document.createElement('canvas'); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h)); return c; }
export function texture(src, { mips = true } = {}) {
  const t = new THREE.Texture(src);
  t.colorSpace = THREE.NoColorSpace; t.premultiplyAlpha = true; t.generateMipmaps = mips;
  t.minFilter = mips ? THREE.LinearMipmapLinearFilter : THREE.LinearFilter; t.magFilter = THREE.LinearFilter;
  t.anisotropy = 4; t.needsUpdate = true; return t;
}
// image -> canvas whose long side is `px`, with `pad` (fraction of the long side) of empty margin on every side;
// downscales by halving steps (no aliasing on 900 px -> 120 px). Returns {c, pad (px in c), w, h (art box in c)}
export function fitImage(img, px, pad = 0.14) {
  const iw = img.naturalWidth || img.width, ih = img.naturalHeight || img.height, k = px / Math.max(iw, ih);
  let src = img, sw = iw, sh = ih;
  while (iw * k < sw / 2.2 && sw > 2) {                       // halving steps
    const c = canvas(sw / 2, sh / 2), g = c.getContext('2d'); g.imageSmoothingQuality = 'high';
    g.drawImage(src, 0, 0, c.width, c.height); src = c; sw = c.width; sh = c.height;
  }
  const w = iw * k, h = ih * k, P = Math.round(Math.max(w, h) * pad);
  const c = canvas(w + 2 * P, h + 2 * P), g = c.getContext('2d'); g.imageSmoothingQuality = 'high';
  g.drawImage(src, P, P, w, h);
  return { c, pad: P, w, h };
}
// silhouette of a canvas (alpha) in one colour, blurred by `blur` px of that canvas
export function silhouette(src, blur = 0, color = '#000000', spread = 0) {
  const c = canvas(src.width, src.height), g = c.getContext('2d');
  if (spread > 0) for (const rr of [spread, spread * .7, spread * .4]) {      // dilation (EDT-like round rim)
    const n = Math.max(16, Math.ceil(2 * Math.PI * rr / 2.5));
    for (let i = 0; i < n; i++) { const a = i / n * Math.PI * 2; g.drawImage(src, Math.cos(a) * rr, Math.sin(a) * rr); }
  }
  g.drawImage(src, 0, 0);
  g.globalCompositeOperation = 'source-in'; g.fillStyle = color; g.fillRect(0, 0, c.width, c.height);
  if (!blur) return c;
  const o = canvas(src.width, src.height), h = o.getContext('2d');
  h.filter = `blur(${blur.toFixed(2)}px)`; h.drawImage(c, 0, 0); return o;
}
// the sticker finish for ANY image (library icons have it baked): white die-cut rim + shaded paper lip
// (STYLE_BIBLE 11b: rim_px ≈ 4.6·(size/100)^0.68 at display size `disp`; lip (+1.5 %, +2.2 %) of S)
export function stickerize(fit, disp) {
  const S = Math.max(fit.w, fit.h), k = S / Math.max(1, disp);         // canvas px per display px
  const rim = Math.max(3, 4.6 * Math.pow(disp / 100, 0.68)) * k;
  const mask = silhouette(fit.c, 0, '#ffffff', rim);
  const c = canvas(fit.c.width, fit.c.height), g = c.getContext('2d');
  const lx = 0.015 * S, ly = 0.022 * S;
  // lip: the backing shifted down-right, shaded white -> #C1BEBD -> #9D9990 at the outer edge
  g.drawImage(silhouette(mask, 0, '#9d9990'), lx, ly);
  g.drawImage(silhouette(mask, 0, '#c1bebd'), lx * .66, ly * .66);
  g.drawImage(silhouette(mask, 0, '#e9e7ec'), lx * .33, ly * .33);
  g.drawImage(mask, 0, 0); g.drawImage(fit.c, 0, 0);
  return c;
}
const IMG = new Map();
export function loadImage(ctx, p) {
  const url = ctx.resolve(p);
  if (!IMG.has(url)) IMG.set(url, (async () => { const im = new Image(); im.src = url; await im.decode(); return im; })());
  return IMG.get(url);
}
// sticker art + its shadow as textures, cached per (source, display size bucket)
const ART = new Map();
export async function stickerArt(ctx, src, disp = 120, { rim = 'auto', res = 2.5 } = {}) {
  const isIcon = typeof src === 'string' && !/[/.]/.test(src);
  // library rims are baked for ~70-160 px icons; heroes / tokens get the measured rim law from the plain cutout
  const useCut = isIcon && rim === 'auto' && (disp > 165 || disp < 55);
  const path = isIcon ? iconUrl(ctx, src, useCut ? 'cut' : 'outline') : src;
  const bucket = Math.pow(2, Math.ceil(Math.log2(Math.max(48, disp * res))));        // texture long side ≈ 2.5x display
  const key = `${path}|${bucket}|${rim}`;
  if (!ART.has(key)) ART.set(key, (async () => {
    let fit = fitImage(trim(await loadImage(ctx, path)), Math.min(1024, bucket));
    if (rim === true || (rim === 'auto' && (!isIcon || useCut))) fit = { ...fit, c: stickerize(fit, disp) };
    const k = Math.max(fit.w, fit.h) / disp;                                         // canvas px per display px
    const shadow = silhouette(fit.c, 7 * k);                                         // blur 6-8 px at display size
    const glow = silhouette(fit.c, 9 * k, '#ffffff', 3 * k);                         // halos (never-built red, glints)
    return { tex: texture(fit.c), shadow: texture(shadow), glow: texture(glow), cw: fit.c.width, ch: fit.c.height,
             aw: fit.w, ah: fit.h, pad: fit.pad, canvas: fit.c };
  })());
  return ART.get(key);
}
// crop an image to its alpha bounding box (library PNGs carry ~15 % transparent margin + the baked pad)
export function trim(img) {
  const iw = img.naturalWidth || img.width, ih = img.naturalHeight || img.height;
  const c = canvas(iw, ih), g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(img, 0, 0);
  const d = g.getImageData(0, 0, iw, ih).data;
  let x0 = iw, y0 = ih, x1 = -1, y1 = -1;
  for (let y = 0; y < ih; y++) for (let x = 0; x < iw; x++) if (d[(y * iw + x) * 4 + 3] > 8) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
  if (x1 < 0) return c;
  const o = canvas(x1 - x0 + 1, y1 - y0 + 1); o.getContext('2d').drawImage(c, -x0, -y0); return o;
}

// ---------------------------------------------------------------------------------------------------------------
// anchors, zoom law, registry, exits
// at: {lon, lat, h?, dx?, dy?} | [lon, lat] | {screen:[x,y]} | 'screen:x,y' | '<beat id>' | {id:'<beat id>', dx, dy}
export const REG = new Map();      // beat id -> {pos(t, f) -> {x,y,ok}, size(t, f) -> px, top(t,f) -> {x,y}}
export function anchor(ctx, at, t, f) {
  if (at == null) return { x: W / 2, y: H / 2, ok: true, screen: true };
  if (typeof at === 'string') {
    const m = at.match(/^screen:\s*([-\d.]+)\s*,\s*([-\d.]+)/);
    if (m) return { x: +m[1], y: +m[2], ok: true, screen: true };
    at = { id: at };
  }
  if (Array.isArray(at)) at = { lon: at[0], lat: at[1] };
  let p;
  if (at.screen) p = { x: at.screen[0], y: at.screen[1], ok: true, screen: true };
  else if (at.id != null) { const r = REG.get(at.id); p = r ? Object.assign({}, r[at.part || 'pos'] ? r[at.part || 'pos'](t, f) : r.pos(t, f)) : { x: W / 2, y: H / 2, ok: false }; }
  else { const q = ctx.project(at.lon, at.lat, at.h || 0); p = { x: q.x, y: q.y, ok: q.visible }; }
  p.x += at.dx || 0; p.y += at.dy || 0;
  return p;
}
// map-anchored size law: px given at the beat's camera; scale ∝ zoom^law (1 = glued to the map, 0.1 = clouds,
// 0 = screen-constant), clamped to [lo, hi] px
export function zoomK(ctx, t0, f) {
  const s0 = ctx.rig.state(t0).span_km, s1 = f && f.cam ? f.cam.span_km : ctx.rig.state(f ? f.t : t0).span_km;
  return s0 > 0 && s1 > 0 ? s0 / s1 : 1;
}
export function sizeAt(ctx, beat, base, f, law = 1, lo = 0, hi = 1e9) {
  if (law === 0 || (beat.at && (beat.at.screen || /^screen:/.test(beat.at)))) return base;
  return clamp(base * Math.pow(zoomK(ctx, beat.t, f), law), lo, hi);
}
// when a beat ends: explicit `exit` (or `until`) time, else it dies with the next camera move (= next shot start)
export function exitTime(ctx, beat, t0 = beat.t) {
  if (beat.exit === false || beat.until === false) return Infinity;
  const e = beat.exit ?? beat.until;
  if (typeof e === 'number') return e;
  if (e && typeof e === 'object' && e.t != null) return e.t;
  const nxt = (ctx.rig.shots || []).find(s => s.t > t0 + 1e-3);
  return nxt ? nxt.t : Infinity;
}
export const exitKind = beat => (beat.exit && typeof beat.exit === 'object' ? beat.exit.kind : beat.out) || 'fade';
// exit transform at time t: {a, sx, sy, s, dy}
export function exitAt(kind, t, tx, dur) {
  if (!(t >= tx)) return { a: 1, s: 1, sy: 1, dy: 0 };
  const u = seg(t, tx, tx + (dur ?? ({ fade: 0.2, sink: 0.2, shrink: 0.27, flick: 0.1, cut: 1e-4 }[kind] ?? 0.2)));
  if (u <= 0) return { a: 1, s: 1, sy: 1, dy: 0 };
  if (kind === 'sink') return { a: u < 1 ? 1 : 0, s: 1, sy: 1 - u * u, dy: 0 };
  if (kind === 'shrink') return { a: 1 - u, s: 1 - u * u * u, sy: 1, dy: 0 };
  if (kind === 'flick') return { a: 1 - u, s: 1, sy: 1, dy: -30 * u };
  if (kind === 'cut') return { a: 0, s: 1, sy: 1, dy: 0 };
  return { a: 1 - u, s: 1, sy: 1, dy: 0 };
}
// per-frame keyframe tables (30 fps), linear between frames so motion-blur sub-frames stay smooth
export function kf(tab, f) {
  if (f <= tab[0][0]) return tab[0].slice(1);
  for (let i = 1; i < tab.length; i++) if (f <= tab[i][0]) {
    const a = tab[i - 1], b = tab[i], p = (f - a[0]) / (b[0] - a[0]);
    return a.slice(1).map((v, j) => v + (b[j + 1] - v) * p);
  }
  return tab[tab.length - 1].slice(1);
}

// ---------------------------------------------------------------------------------------------------------------
// ENTRY tables (u = s since the entry start). Return {sx, sy, a, dy (px), rot (deg), glass, bias, lift (px above the
// ground, for the shadow), contact (true from the landing frame)} — measured at 30 fps (icons.md §3.1, strips in
// learned/stills/icons_anim_*): pop = scales 492.917-493.117, rise = Aztec 55.617-55.683, drop = trophy 16.383-16.55.
export const ENTRY = {
  // E1 GHOST-POP: f0 glass ghost .58 α.4 -> .88 -> 1.07 -> 1.02 -> 1 (easeOutBack-like, 0.13 s). o.from = ghost
  // scale (1.15 = the 'big ghost' that settles DOWN, ease-out-back), o.rot0 = settling rotation (deg)
  pop(u, o = {}) {
    const f = u * FPS + 1e-4, s0 = o.from ?? 0.58;
    // ref strip (scales 492.917-493.05): the glass ghost lasts 2 frames (f1 .86 still glass), colour from f2
    const tab = s0 > 1 ? [[0, s0, .35, 1], [1, .96, .9, .25], [2, 1.025, 1, 0], [3, 1, 1, 0]]
                       : [[0, s0, .4, 1], [1, .86, .9, .8], [2, 1.06, 1, 0], [3, 1.02, 1, 0], [4, 1, 1, 0]];
    const [s, a, glass] = kf(tab, f);
    const rot = o.rot0 ? o.rot0 * (1 - seg(f, 0, 5)) * (1 - seg(f, 0, 5)) : 0;
    return { sx: s, sy: s, a, glass, rot, done: f >= tab[tab.length - 1][0] };
  },
  // big ghost 110-120 % at α .35 settling down with an ease-out-back (HUD fly-in look; job spec for #59 variant)
  ghost(u, o = {}) { return ENTRY.pop(u, Object.assign({}, o, { from: o.from ?? 1.15 })); },
  // E2 RISE-FROM-MAP (Potosí 84.617-84.717 strip): f0 wide flat footprint (sx 1.3 sy .25 α .4 glass), f1 (1.15, .6)
  // α .85, f2 full height +3 %, f3 settle; pivot = the base; the ground ring starts small at the base (device)
  rise(u) {
    const [sx, sy, a, glass] = kf([[0, 1.3, .25, .4, .7], [1, 1.15, .6, .85, .3], [2, 1, 1.03, 1, 0], [3, 1, 1, 1, 0]], u * FPS + 1e-4);
    return { sx, sy, a, glass, pivot: 'bottom', done: u * FPS >= 3 };
  },
  // E3 DROP-AND-SQUASH: falls o.fall px (300) in 3 frames accelerating, contact = squash (1.25, .45), next frame
  // stretch (.95, 1.1), settle; pivot base; o.squash / o.stretch override (.45 / 1.1)
  // (trophy 16.383-16.55 strip: -250 px, -110 px, on the ground f2 (falling stretch), SQUASH f3, stretch f4, 1 f5)
  drop(u, o = {}) {
    const f = u * FPS + 1e-4, fall = o.fall ?? 250, q = o.squash ?? .45, st = o.stretch ?? 1.1;
    if (f < 2) { const yy = f < 1 ? -fall + .56 * fall * f : -.44 * fall * (2 - f);
      return { sx: .96, sy: 1.08, a: 1, dy: yy, lift: -yy, pivot: 'bottom' }; }
    const [sx, sy] = kf([[2, .96, 1.08], [3, 1 + (1 - q) * .45, q], [4, .95, st], [5, 1, 1]], f);
    return { sx, sy, a: 1, dy: 0, lift: 0, pivot: 'bottom', contact: f >= 3, done: f >= 5 };
  },
  // E6 SLAM: f0 1.6x blurred (mip bias) α .85, f1 1.0, no overshoot; contact on f1 (ring + dashes by the device)
  slam(u, o = {}) {
    const f = u * FPS + 1e-4, s0 = o.from ?? 1.6;
    const [s, a, bias] = kf([[0, s0, .85, 3.2], [1, 1, 1, 0], [2, 1, 1, 0]], f);
    return { sx: s, sy: s, a, bias, contact: f >= 1, done: f >= 2 };
  },
  // E11 GROW-OUT: 0.3 -> 1.05 -> 1 anchored at the base (0.2 s)
  grow(u) { const [s] = kf([[0, .3], [4, 1.05], [6, 1]], u * FPS); return { sx: s, sy: s, a: Math.min(1, u * FPS / 1.5 + .3), pivot: 'bottom', done: u * FPS >= 6 }; },
  none() { return { sx: 1, sy: 1, a: 1, done: true }; },
};
export function entryAt(name, u, o) { return (ENTRY[name] || ENTRY.pop)(u, o); }

// a sticker = shadow quad + body quad (+ optional coloured halo from the glow silhouette)
export class Sticker {
  static async create(ctx, src, size, order, opts = {}) {
    return new Sticker(ctx, await stickerArt(ctx, src, size, opts), order, Object.assign({ slug: typeof src === 'string' && !/[/.]/.test(src) ? src : null }, opts));
  }
  constructor(ctx, art, order, opts = {}) {
    this.art = art;
    this.halo = opts.halo ? new Quad(ctx, art.glow, order - 0.0003, { solid: opts.halo }) : null;
    this.shadow = opts.shadow === false ? null : new Quad(ctx, art.shadow, order - 0.0002, { solid: '#000000' });
    this.body = new Quad(ctx, art.tex, order);
    // STYLE_BIBLE 7(c): inside 3D (camera pitched) stickers stand as billboards on a soft BLOB shadow on the ground
    this.blob = opts.blob === false ? null : [new Shape(ctx, order - 0.0005), new Shape(ctx, order - 0.00045)];
    const st = smokeStacks(opts.smoke, opts.slug);
    this.smoke = st ? new Smoke(ctx, st, order + 0.0005, opts.seed ?? 0) : null;
  }
  set order(v) {
    this.body.order = v; if (this.shadow) this.shadow.order = v - 0.0002; if (this.halo) this.halo.order = v - 0.0003;
    if (this.blob) { this.blob[0].order = v - 0.0005; this.blob[1].order = v - 0.00045; }
    if (this.smoke) this.smoke.order = v + 0.0005;
  }
  // the art box (rim included) in px for a display size: {w, h}
  box(size) { const k = size / Math.max(this.art.aw, this.art.ah); return { w: this.art.aw * k, h: this.art.ah * k }; }
  // s: {x, y (px of the pivot), size (long side px), pivot 'center'|'bottom', sx, sy, rot, alpha, dy, glass, bias,
  //     color, colorAmt, lift (px: shadow stays on the ground, drifts + fades), shadowA (.45), halo (0..1), haloColor,
  //     ground (0..1 = how 3D the camera is: blob shadow weight, see ground3d(f)), smokeT (s since the sticker landed)}
  draw(s) {
    const A = this.art, k = s.size / Math.max(A.aw, A.ah), w = A.cw * k, h = A.ch * k;
    const pivot = s.pivot === 'bottom' ? [0.5, (A.pad + A.ah) / A.ch] : [0.5, 0.5];
    const a = s.alpha ?? 1, dy = s.dy || 0, L = s.lift || 0, g3 = this.blob ? clamp(s.ground || 0) : 0;
    const o = { x: s.x, y: s.y + dy, w: w * (s.sx ?? 1), h: h * (s.sy ?? 1), pivot, rot: s.rot || 0, alpha: a,
                glass: s.glass || 0, bias: s.bias || 0, color: s.color, colorAmt: s.colorAmt || 0 };
    if (!this.body.place(o)) { this.hide(); return; }
    const bw = A.aw * k * (s.sx ?? 1), bh = A.ah * k;                      // art box on screen (rim included)
    const gy = s.pivot === 'bottom' ? s.y : s.y + bh * (s.sy ?? 1) / 2;    // the ground point under the sticker
    if (g3 > 0.003) {
      // blob = wide soft dark ellipse + tighter contact core at the base, nudged down-right (sun upper-left), stays on
      // the ground while the sticker is lifted (drop) and fades/spreads with the height
      // (the body hides the back half, so the pool is centred a little IN FRONT of the base to read on busy relief)
      const ba = a * g3 * (1 - .55 * (s.glass || 0)) * Math.max(.25, 1 - L / 300), sp = 1 + L / 400;
      this.blob[0].place({ x: s.x + .10 * bw, y: gy + .035 * bh, r: 0, w: 1.1 * bw * sp, soft: .2 * bw * sp, flat: .36, color: '#120c06', alpha: .66 * ba });
      this.blob[1].place({ x: s.x + .05 * bw, y: gy + .005 * bh, r: 0, w: .8 * bw * sp, soft: .07 * bw * sp, flat: .2, color: '#0a0603', alpha: .6 * ba });
    } else if (this.blob) { this.blob[0].hide(); this.blob[1].hide(); }
    if (this.smoke) {
      if (s.smokeT != null && s.smokeT >= 0) this.smoke.draw(s.smokeT, s.x - bw / 2, s.y + dy - (s.pivot === 'bottom' ? bh * (s.sy ?? 1) : bh * (s.sy ?? 1) / 2), bw, bh * (s.sy ?? 1), a, s.size);
      else this.smoke.hide();
    }
    if (this.shadow) {
      const sa = a * (s.shadowA ?? .45) * (1 - .55 * (s.glass || 0)) * Math.max(.3, 1 - L / 500) * (1 - .45 * g3);
      // a lifted sticker (drop, flight) keeps its shadow close below it, offset + blur + fade growing with height
      this.shadow.place(Object.assign({}, o, { x: s.x + 3 + L * .1, y: s.y + dy + 5 + L * .14, alpha: sa, glass: 0, colorAmt: 0, bias: (s.bias || 0) + L / 150 }));
    }
    if (this.halo) {
      const ha = a * (s.halo ?? 0);
      this.halo.place(Object.assign({}, o, { w: o.w * 1.04, h: o.h * 1.04, alpha: ha, glass: 0, colorAmt: 0, color: s.haloColor }));
    }
  }
  hide() {
    this.body.hide(); if (this.shadow) this.shadow.hide(); if (this.halo) this.halo.hide();
    if (this.blob) this.blob.forEach(q => q.hide()); if (this.smoke) this.smoke.hide();
  }
  dispose() {
    this.body.dispose(); if (this.shadow) this.shadow.dispose(); if (this.halo) this.halo.dispose();
    if (this.blob) this.blob.forEach(q => q.dispose()); if (this.smoke) this.smoke.dispose();
  }
}
// how "3D" the frame is for billboards: 0 on the top-down map, 1 from ~22° camera pitch (terrain plunge / sets)
export const ground3d = f => { const p = Math.abs((f && f.cam && f.cam.pitch) || 0); const x = clamp((p - 6) / 16); return x * x * (3 - 2 * x); };

// ---------------------------------------------------------------------------------------------------------------
// SMOKE WISPS (STYLE_BIBLE 5f / DEVICE_LIBRARY 105: chimney smoke = white soft puffs α .4, rising 3 %H/s, 1.5 s life).
// Emitters = points in the art box (0..1, y down) at the TOP of the art's own baked plumes, so the wisps carry the
// painted smoke on. Closed form in t: puff n of stack j is born at t = j·φ + n·period, lives `life` s.
export const SMOKE_STACKS = {                 // measured on the _outline art (top of each baked plume, 2026-10-10)
  factory: [[.66, .07], [.85, .12], [.95, .27]],
  coal_power_plant: [[.37, .08], [.50, .16]],
};
function smokeStacks(o, slug) {
  if (!o) return null;
  if (Array.isArray(o)) return o.length && Array.isArray(o[0]) ? o : null;
  return SMOKE_STACKS[o === true || o === 'auto' ? slug : o] || null;
}
export class Smoke {
  constructor(ctx, stacks, order, seed = 0) {
    this.stacks = stacks; this.period = 0.28; this.life = 1.6;
    const per = Math.ceil(this.life / this.period) + 1;
    this.q = stacks.flatMap(() => Array.from({ length: per * 2 }, () => new Shape(ctx, order)));
    this.ph = stacks.map((_, j) => ((seed * 0.37 + j * 0.53) % 1) * this.period);
  }
  set order(v) { this.q.forEach(s => (s.order = v)); }
  // u = s since the sticker landed; (x0, y0) = top-left of the art box on screen, bw/bh its size; size = sticker px
  draw(u, x0, y0, bw, bh, alpha, size) {
    const P = this.period, Lf = this.life, k = Math.pow(Math.max(30, size) / 100, .6);
    // ref 135.5-136.4: a soft column ~40 x 100 px of overlapping white puffs (α .35-.45) rising from the chimney
    const rise = 38 * k, wind = 8 * k, r0 = .075 * size, per = this.q.length / this.stacks.length / 2;
    let qi = 0;
    this.stacks.forEach(([fx, fy], j) => {
      const nNow = Math.floor((u - this.ph[j]) / P);
      for (let m = 0; m < per; m++) {
        const n = nNow - m, born = this.ph[j] + n * P, age = u - born;
        const q1 = this.q[qi++], q2 = this.q[qi++];
        if (n < 0 || age < 0 || age > Lf) { q1.hide(); q2.hide(); continue; }
        const p = age / Lf, h = Math.sin((n * 12.9898 + j * 78.233) * 1.7) * 43758.5453, jit = h - Math.floor(h);
        const x = x0 + fx * bw + wind * age * (1 + .4 * jit) + 3 * k * Math.sin(age * 4 + n);
        const y = y0 + fy * bh - rise * age * (1 - .25 * p);
        const r = r0 * (1 + 1.1 * p) * (.85 + .3 * jit), fade = Math.min(1, age / .2) * (1 - p) * (1 - p * .25);
        const A = .42 * fade * alpha;
        q1.place({ x, y, r: 0, w: 2 * r, soft: .7 * r, flat: 1.3, color: '#f4f2ee', alpha: A });
        q2.place({ x: x - .2 * r, y: y - .3 * r, r: 0, w: 1.2 * r, soft: .45 * r, flat: 1.2, color: '#ffffff', alpha: A * .5 });
      }
    });
    for (; qi < this.q.length; qi++) this.q[qi].hide();
  }
  hide() { this.q.forEach(s => s.hide()); }
  dispose() { this.q.forEach(s => s.dispose()); }
}

// ---------------------------------------------------------------------------------------------------------------
// RING / BURST presets (DEVICE_LIBRARY 70). fn(u s since start, k size scale, o beat opts) -> [shape params] (px @1080
// x k, colours from the reference). dur = when the preset is over (the device hides it after).
const eo = x => 1 - Math.pow(1 - clamp(x), 3), eo2 = x => 1 - Math.pow(1 - clamp(x), 2);
const dashes = (u, k, col, n = 12, r0 = 30, travel = 65, dur = .3, len = 46, w = 8, phase = .5) => {
  const p = seg(u, 0, dur); if (p >= 1) return [];
  return [{ kind: 'spokes', n, r: (r0 + travel * eo2(p)) * k, len: len * (1 - .7 * p) * k, w: w * (1 - .5 * p) * k, color: col, alpha: 1 - p * p, phase, glow: 3 * k, glowA: .35 }];
};
export const RINGS = {
  shockwave: { dur: .75, f(u, k) { const f = u * FPS, r = lerp(19, 192, eo(f / 2)) * k, th = 1 - seg(u, .47, .75);
    return [{ r, w: 23 * k * (.35 + .65 * th), glow: 14 * k, glowA: .5, alpha: th, color: '#ffffff' }, ...dashes(u, k, '#ffffff', 9, r / k * 1.05, 40, .35, 40, 7)]; } },
  highlight: { dur: .9, f(u, k, o = {}) {
    const R = (o.r ?? 90) * k, out = [];
    for (const d of [0, .2]) { const v = u - d; if (v < 0) continue;
      const pop = v < .15 ? lerp(.6, 1.06, eo(v / .15)) : v < .2 ? lerp(1.06, 1, (v - .15) / .05) : 1 + .15 * seg(v, .35, .75);
      const brk = seg(v, .35, .45), a = 1 - seg(v, .45, .75); if (a <= 0) continue;
      out.push({ r: R * pop * (d ? .82 : 1), w: 20 * k, glow: 12 * k, glowA: .5, color: o.color || '#ffc93c', alpha: a, n: brk > 0 ? 8 : 0, duty: 1 - .45 * brk }); }
    return out; } },
  port: { dur: .6, f(u, k, o = {}) { const p = seg(u, 0, .6); return [{ r: lerp(90, 155, eo(p)) * k, w: 14 * k, glow: 6 * k, color: o.color || '#f9c23c', alpha: 1 - p * p }]; } },
  landing: { dur: .6, f(u, k, o = {}) { const p = seg(u, 0, .6); return [{ r: lerp(130, 230, eo(p)) * k, w: 10 * k, glow: 6 * k, color: o.color || '#ffffff', alpha: (1 - p) * .9 }]; } },
  alert: { dur: .9, f(u, k, o = {}) { return [{ r: (o.r ?? 200) * k * lerp(.6, 1, eo(u / .2)), w: 24 * k, glow: 14 * k, color: o.color || '#ff4a2c', alpha: 1 - seg(u, .6, .9) }]; } },
  ripple: { dur: .6, f(u, k) { const p = seg(u, 0, .6); return [{ r: 300 * eo2(p) * k, w: 6 * k, glow: 4 * k, color: '#1a1410', alpha: .35 * (1 - p) }]; } },
  conflict: { dur: .6, f(u, k, o = {}) { const R = 77 * k, f = seg(u, 0, .15), p = seg(u, .15, .6);
    return [{ r: u < .15 ? R * eo(f) : lerp(R, 1.5 * R, eo(p)), w: u < .15 ? 6 * k : lerp(18, 4, p) * k, fill: u < .15 ? 1 : 1 - seg(u, .15, .25), glow: 8 * k, color: o.color || '#ff6a2a', alpha: 1 - p }]; } },
  impact: { dur: .45, f(u, k) { const p = seg(u, 0, .45), r = lerp(45, 75, eo(p)) * k;
    return [{ r, w: 9 * k, glow: 10 * k, color: '#f7931e', alpha: 1 - p }, { kind: 'spokes', n: 14, r: r * .9, len: 18 * k * (1 - p), w: 10 * k, color: '#ffb347', alpha: 1 - p }]; } },
  dashes: { dur: .35, f(u, k, o = {}) { return dashes(u, k, o.color || '#f6c933', o.n ?? 12, (o.r ?? 30), 65, o.dur ?? .3, 46, 8); } },
  flare: { dur: .65, f(u, k) { const p = seg(u, 0, .65), a = 1 - p * p;
    return [{ kind: 'star', r: 48 * k * (1 + .3 * eo(p)), w: 3 * k, glowA: .6, color: '#ffffff', alpha: a, spin: 20 * p },
      { kind: 'rays', n: 30, r: lerp(115, 190, eo(p)) * k, len: 0, duty: .12, soft: .03, color: '#f7d35a', alpha: a * .9 },
      ...dashes(u, k, '#f7d35a', 12, 90, 70, .65, 40, 7)]; } },
  spotlight: { dur: 1e9, f(u, k, o = {}) { return [{ kind: 'rays', n: o.n ?? 9, r: (o.r ?? 120) * k, len: (o.inner ?? 0) * k, duty: .3, soft: .06, color: o.color || '#ffe093', alpha: (o.alpha ?? .8) * eo(u / .25), spin: u * (o.speed ?? 18) }]; } },
  // screen-wide red shock (seal 130.70-131.65, fitted circles 0.1 s apart: r = 110, 210, 311, 411, 511, 608, 706, 806 px
  // = LINEAR 1000 px/s from the landing, full strength until it leaves the frame; core #FF4B2A ~8 px + soft glow,
  // >50 % width 41 -> 22 px). Screen-constant (no zoom k). o.speed px/s, o.reach = px to the farthest frame corner.
  shock_red: { dur: 2.5, f(u, k, o = {}) { const R = o.reach ?? 1400, r = 10 + (o.speed ?? 1000) * u, p = clamp(r / R);
    if (r > R + 40) return [];
    return [{ r, w: lerp(10, 6, p), glow: lerp(22, 15, p), glowA: .62, soft: 1.2, color: o.color || '#ff4b2a', alpha: 1 - seg(r, R - 60, R + 40) * .6 }]; } },
  // winner landing (trophy 16.483-16.75): a luminous yellow disc + soft bright ring growing r 5 -> 9 %W
  glow: { dur: .55, f(u, k, o = {}) { const p = seg(u, 0, .55); return [{ r: lerp(96, 173, eo(p)) * k, w: 18 * k, glow: 30 * k, glowA: .8, soft: 7 * k, color: o.color || '#ffd34a', alpha: (1 - p * p) * .9, flat: o.flat ?? 1, fill: .55 * (1 - p) }]; } },
  heavy: { dur: .3, f(u, k) { const p = seg(u, 0, .3); return [{ r: lerp(60, 110, eo(p)) * k, w: 12 * k, glow: 6 * k, color: '#504030', alpha: .5 * (1 - p), flat: .5, fill: .35 * (1 - p) }]; } },
  // rise ring (Potosí 84.62-84.85): starts small at the base, double thin white ellipse (flat .3) growing to .7 x the
  // sticker width (o.base px) while fading
  ground: { dur: .4, f(u, k, o = {}) { const p = seg(u, 0, .4), R = o.base ?? 110, r = lerp(.12, .72, eo(p)) * R;
    return [{ r, w: 3.5, glow: 5, glowA: .45, color: '#ffffff', alpha: .85 * (1 - p * p), flat: .3 }, { r: r * .8, w: 2.5, glow: 3, color: '#ffffff', alpha: .6 * (1 - p), flat: .3 }]; } },
  glint: { dur: .4, f(u, k) { const p = seg(u, 0, .4); return [{ kind: 'star', r: 9 * k * Math.sin(Math.PI * p) * 1.6, w: 1.6 * k, glowA: .5, color: '#ffffff', alpha: 1, spin: 45 * p }]; } },
  stamp_ring: { dur: .4, f(u, k) { const p = seg(u, 0, .4); return [{ r: lerp(110, 70, eo(p)) * k, w: 20 * k, glow: 25 * k, glowA: .5, color: '#ff4a2e', alpha: 1 - p * p }]; } },
};
// names the director / ENGINE_REQUIREMENTS §8 use for presets (resolved everywhere a preset name is read)
export const RING_ALIAS = { red_shock: 'shock_red', shock: 'shockwave', winner: 'glow', stamp: 'stamp_ring', rise: 'ground' };
export const ringName = n => (RINGS[n] ? n : RING_ALIAS[n] || n);
// a pool of Shape quads that draws one preset at an anchor
export class RingFx {
  constructor(ctx, order, n = 3) { this.ctx = ctx; this.q = Array.from({ length: n }, () => new Shape(ctx, order)); }
  draw(preset, u, x, y, k = 1, o = {}) {
    const P = RINGS[ringName(preset)] || RINGS.highlight;
    if (o.reach == null) o = Object.assign({ reach: Math.max(Math.hypot(x, y), Math.hypot(W - x, y), Math.hypot(x, H - y), Math.hypot(W - x, H - y)) }, o);
    const list = u >= 0 && u <= P.dur ? P.f(u, k, o) : [];
    this.q.forEach((s, i) => (list[i] ? s.place(Object.assign({ x, y }, list[i], { alpha: (list[i].alpha ?? 1) * (o.alpha ?? 1) })) : s.hide()));
  }
  hide() { this.q.forEach(s => s.hide()); }
  dispose() { this.q.forEach(s => s.dispose()); }
}

// ---------------------------------------------------------------------------------------------------------------
// regions + placement (icon_noun_stagger, pawn_people): outlines from the stage packs' regions.json (world units)
const REGJ = new Map();
function packBases(ctx) {
  const tl = ctx.timeline || {}, w = tl.world || {}, out = [];
  for (const p of [w.stage, w.detail, ...(tl.shots || []).flatMap(s => [s.stage, s.detail])]) if (p && !out.includes(p)) out.push(p);
  return out;
}
export async function regionPolys(ctx, key) {
  const k = String(key).toUpperCase();
  for (const base of packBases(ctx)) {
    const url = ctx.resolve(base.replace(/manifest\.json$/, '').replace(/\/?$/, '/') + 'regions.json');
    if (!REGJ.has(url)) REGJ.set(url, fetch(url).then(r => r.ok ? r.json() : null).catch(() => null));
    const j = await REGJ.get(url); if (!j || !j.regions) continue;
    const r = j.regions.find(r => [r.id, r.a3, r.name, r.key].some(v => v != null && String(v).toUpperCase() === k));
    if (r && r.polys) return r.polys.map(poly => poly[0]);         // outer rings, [[x,y],...] world units
  }
  return null;
}
const inRing = (x, y, ring) => { let c = false; for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) { const [xi, yi] = ring[i], [xj, yj] = ring[j]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c; } return c; };
const ringArea = ring => { let a = 0; for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) a += (ring[j][0] + ring[i][0]) * (ring[j][1] - ring[i][1]); return Math.abs(a / 2); };
// seeded Poisson-disc darts inside polygons (world units) -> [{x, y}] (count may come back smaller for tiny regions)
export function scatter(polys, count, rnd, { spacing = 0.8, margin = 0 } = {}) {
  const rings = polys.filter(r => r.length > 2), area = rings.reduce((a, r) => a + ringArea(r), 0);
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const r of rings) for (const [x, y] of r) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
  let d = spacing * Math.sqrt(area / Math.max(1, count));
  const pts = [];
  for (let pass = 0; pass < 6 && pts.length < count; pass++, d *= 0.8)
    for (let tries = 0; tries < count * 60 && pts.length < count; tries++) {
      const x = x0 + (x1 - x0) * rnd(), y = y0 + (y1 - y0) * rnd();
      if (!rings.some(r => inRing(x, y, r))) continue;
      if (margin > 0 && [[margin, 0], [-margin, 0], [0, margin], [0, -margin]].some(([a, b]) => !rings.some(r => inRing(x + a, y + b, r)))) continue;
      if (pts.some(p => (p.x - x) ** 2 + (p.y - y) ** 2 < d * d)) continue;
      pts.push({ x, y });
    }
  return pts;
}
// order a set of {lon,lat} by a spatial sweep (icons.md 3.4: never random time): 'W-E','E-W','N-S','S-N','ring','dist'
export function sweepSort(pts, sweep = 'W-E', from = null) {
  const c = from || { lon: pts.reduce((a, p) => a + p.lon, 0) / pts.length, lat: pts.reduce((a, p) => a + p.lat, 0) / pts.length };
  const key = { 'W-E': p => p.lon, 'E-W': p => -p.lon, 'N-S': p => -p.lat, 'S-N': p => p.lat,
    ring: p => (Math.atan2(-(p.lat - c.lat), p.lon - c.lon) + Math.PI * 2.5) % (Math.PI * 2),      // clockwise from 12 o'clock
    dist: p => Math.hypot(p.lon - c.lon, p.lat - c.lat) }[sweep] || (p => p.lon);
  return pts.slice().sort((a, b) => key(a) - key(b));
}
