// TERRA post (owner: camtext; temporal layer samples: fix-camtext, see shutter.js): scene -> render target -> [camera
// motion blur] -> [defocus H/V] -> final pass
// (radial zoom blur, tilt-shift, grade, exposure, spotlight, vignette, grain, fade/flash); the 2D overlay canvas
// (screen space: HUD, cards, headlines) sits above it and is never blurred or graded (STYLE_BIBLE 5g).
// Per-frame params live in post.p (reset from the base every frame; devices change them in pre/update):
//   vignette, vignette_radius, vignette_soft, vignette_tilt, vignette_color, exposure (x), sat, contrast, bright, tint,
//   tint_amt, fade + fade_color (flash / wash), zoom_blur + zoom_center (radial, fraction of the distance),
//   defocus (gaussian sigma in 1080p px, map layer only), motion_blur (0..1 scale of the camera-velocity blur, default 1),
//   spotlight {x, y, r, soft, amt} (outside x (1-amt), logical px), hud_dim (1 = HUD full, 0.4 in grim moods; read by HUD
//   devices), grain, tilt*, fxaa, map_blur_only (true: camera blur + defocus on the MAP only, stickers/characters on it stay
//   readable and take their motion blur from shutter.js samples - rack-focus variant, fix-camtext).
import * as THREE from 'three';
import { rgb } from './util.js';

const VERT = /* glsl */`out vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy * 2., 0., 1.); }`;
// camera motion blur: the map moves rigidly (similarity) during the shutter; uMa / uMb map this frame's pixel to where
// its content was at shutter open / close (pixel coords, y up), the colour is averaged along that segment
const MOTION = /* glsl */`
precision highp float;
uniform sampler2D tSrc; uniform vec2 uRes; uniform mat3 uMa, uMb; uniform float uTaps;
in vec2 vUv; out vec4 fragOut;
void main(){
  vec2 p = vUv * uRes;
  vec2 a = (uMa * vec3(p, 1.)).xy, b = (uMb * vec3(p, 1.)).xy;
  vec3 acc = vec3(0.); float n = 0.;
  for (int i = 0; i < 40; i++) { if (float(i) >= uTaps) break; float k = (float(i) + .5) / uTaps;
    acc += texture(tSrc, mix(a, b, k) / uRes).rgb; n += 1.; }
  fragOut = vec4(acc / n, 1.);
}`;
// temporal layer samples (shutter.js): add one premultiplied sample x w into the half-float accumulator; composite the
// averaged layers over the camera-blurred map
const ACC = /* glsl */`
precision highp float; uniform sampler2D tSrc; uniform float uW; in vec2 vUv; out vec4 fragOut;
void main(){ fragOut = texture(tSrc, vUv) * uW; }`;
const COMP = /* glsl */`
precision highp float; uniform sampler2D tMap, tAcc; in vec2 vUv; out vec4 fragOut;
void main(){ vec4 a = texture(tAcc, vUv); fragOut = vec4(a.rgb + texture(tMap, vUv).rgb * (1. - clamp(a.a, 0., 1.)), 1.); }`;
const GAUSS = /* glsl */`
precision highp float;
uniform sampler2D tSrc; uniform vec2 uRes; uniform vec2 uDir; uniform float uSigma;
in vec2 vUv; out vec4 fragOut;
void main(){
  float s = max(uSigma, .5); vec3 acc = texture(tSrc, vUv).rgb; float wsum = 1.;
  float step = max(1., s / 6.);                       // <= 25 taps per side whatever the radius
  for (int i = 1; i <= 25; i++) { float x = float(i) * step; if (x > 3. * s) break; float w = exp(-.5 * x * x / (s * s));
    vec2 o = uDir * x / uRes; acc += (texture(tSrc, vUv + o).rgb + texture(tSrc, vUv - o).rgb) * w; wsum += 2. * w; }
  fragOut = vec4(acc / wsum, 1.);
}`;
const FRAG = /* glsl */`
precision highp float;
uniform sampler2D tScene; uniform vec2 uRes; uniform float uTime;
uniform float uVig, uVigRadius, uVigSoft, uVigTilt; uniform vec3 uVigColor;
uniform float uGrain, uGrainSize;
uniform float uTilt, uTiltCenter, uTiltWidth;            // tilt-shift: max blur px, band centre (0 top..1 bottom), half width
uniform float uZoomBlur; uniform vec2 uZoomCenter;       // radial blur strength (fraction of the distance), centre 0..1 (y down)
uniform float uSat, uContrast, uBright, uExposure; uniform vec3 uTint; uniform float uTintAmt;
uniform vec4 uSpot; uniform vec2 uSpotAmt;               // spotlight: centre px (y down), radius, soft | amount, on
uniform vec4 uFade;                                      // rgb, alpha
uniform float uFxaa;                                     // 1 = FXAA (3D silhouettes / meshes; MSAA is far too slow on ANGLE Metal)
in vec2 vUv; out vec4 fragOut;
float lumi(vec3 c){ return dot(c, vec3(.299, .587, .114)); }
vec3 fxaa(vec2 uv){
  vec2 px = 1. / uRes;
  vec3 rgbM = texture(tScene, uv).rgb;
  float lNW = lumi(texture(tScene, uv + vec2(-.5, -.5) * px).rgb), lNE = lumi(texture(tScene, uv + vec2(.5, -.5) * px).rgb);
  float lSW = lumi(texture(tScene, uv + vec2(-.5, .5) * px).rgb), lSE = lumi(texture(tScene, uv + vec2(.5, .5) * px).rgb);
  float lM = lumi(rgbM);
  float lMin = min(lM, min(min(lNW, lNE), min(lSW, lSE))), lMax = max(lM, max(max(lNW, lNE), max(lSW, lSE)));
  if (lMax - lMin < max(.0312, lMax * .125)) return rgbM;
  vec2 dir = vec2(-((lNW + lNE) - (lSW + lSE)), ((lNW + lSW) - (lNE + lSE)));
  float red = max((lNW + lNE + lSW + lSE) * .03125, 1. / 128.);
  dir = clamp(dir / (min(abs(dir.x), abs(dir.y)) + red), vec2(-8.), vec2(8.)) * px;
  vec3 a = .5 * (texture(tScene, uv + dir * (1. / 3. - .5)).rgb + texture(tScene, uv + dir * (2. / 3. - .5)).rgb);
  vec3 b = a * .5 + .25 * (texture(tScene, uv - dir * .5).rgb + texture(tScene, uv + dir * .5).rgb);
  float lB = lumi(b);
  return (lB < lMin || lB > lMax) ? a : b;
}
float hash(vec2 p){ vec3 p3 = fract(vec3(p.xyx) * .1031); p3 += dot(p3, p3.yzx + 33.33); return fract((p3.x + p3.y) * p3.z); }
void main(){
  vec2 uv = vUv;
  vec3 c = uFxaa > 0. ? fxaa(uv) : texture(tScene, uv).rgb;
  if (uZoomBlur > 0.) {
    vec2 ctr = vec2(uZoomCenter.x, 1. - uZoomCenter.y);
    vec3 acc = vec3(0.); float n = 0.;
    for (int i = 0; i < 32; i++) { float k = (float(i) + .5) / 32. - .5; acc += texture(tScene, mix(uv, ctr, k * uZoomBlur)).rgb; n += 1.; }
    c = acc / n;
  }
  if (uTilt > 0.) {
    float y = 1. - uv.y;
    float b = uTilt * smoothstep(uTiltWidth, uTiltWidth + .25, abs(y - uTiltCenter));
    if (b > .3) {
      vec3 acc = c; float n = 1.;
      for (int i = 0; i < 16; i++) {
        float a = float(i) * 2.3999632, r = sqrt((float(i) + .5) / 16.) * b;
        acc += texture(tScene, uv + vec2(cos(a), sin(a)) * r / uRes).rgb; n += 1.;
      }
      c = acc / n;
    }
  }
  // grade: exposure (dark beats x0.52, lightning x1.4), saturation, contrast
  c *= uExposure;
  float l = dot(c, vec3(.299, .587, .114));
  c = mix(vec3(l), c, uSat);
  c = (c - .5) * uContrast + .5 + uBright;
  c = mix(c, c * uTint, uTintAmt);
  // spotlight: everything outside the subject circle x (1 - amt)  (STYLE_BIBLE 5b, x0.65)
  if (uSpotAmt.y > 0.) {
    vec2 fp = vec2(uv.x, 1. - uv.y) * uRes / (uRes.y / 1080.);
    float o = smoothstep(uSpot.z, uSpot.z + max(uSpot.w, 1.), length(fp - uSpot.xy));
    c *= 1. - uSpotAmt.x * o;
  }
  // vignette (maplook 7a, measured over the whole reference): elliptical radius r (1 = touches the frame edges),
  // flat until r ~0.95, darkening only the CORNERS; the NW 'room light' makes TL lightest and BR darkest:
  // corner multiplier = 1 - (uVig + uVigTilt * lin), lin = -1 at TL .. +1 at BR (ref: TL .89, TR/BL .72, BR .58)
  vec2 q = (vec2(uv.x, 1. - uv.y) - .5) * 2.;
  float lin = (q.x + q.y) * .5;
  float v = smoothstep(uVigRadius, uVigRadius + uVigSoft, length(q)) * clamp(uVig + uVigTilt * lin, 0., 1.);
  c = mix(c, c * uVigColor, v);
  if (uGrain > 0.) {
    vec2 g = floor(gl_FragCoord.xy / uGrainSize);
    float n = hash(g + fract(uTime * 7.123) * 917.) + hash(g * 1.7 + fract(uTime * 3.71) * 311.) - 1.;
    c += n * uGrain;
  }
  c = mix(c, uFade.rgb, uFade.a);
  fragOut = vec4(clamp(c, 0., 1.), 1.);
}`;

export const POST_DEFAULTS = {
  vignette: 0.28, vignette_radius: 0.95, vignette_soft: 0.47, vignette_tilt: 0.155, vignette_color: '#000000',
  grain: 0.0, grain_size: 1.0, tilt: 0, tilt_center: 0.5, tilt_width: 0.18,
  zoom_blur: 0, zoom_center: [0.5, 0.5], fxaa: 'auto', sat: 1, contrast: 1, bright: 0, exposure: 1, tint: '#ffffff', tint_amt: 0,
  fade: 0, fade_color: '#000000', defocus: 0, motion_blur: 1, spotlight: null, hud_dim: 1, map_blur_only: false,
};

function rtOf(w, h, samples = 0, depth = true) {
  const rt = new THREE.WebGLRenderTarget(w, h, { samples, type: THREE.UnsignedByteType, depthBuffer: depth });
  rt.texture.colorSpace = THREE.NoColorSpace; return rt;
}
function pass(frag, uniforms) {
  const mat = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader: VERT, fragmentShader: frag, uniforms, depthTest: false, depthWrite: false });
  const sc = new THREE.Scene(); sc.add(new THREE.Mesh(new THREE.PlaneGeometry(1, 1), mat)); return { mat, sc, U: uniforms };
}
export class Post {
  constructor(renderer, w, h, samples = 0) {
    this.renderer = renderer; this.w = w; this.h = h;
    this.rt = rtOf(w, h, samples); this.rtB = rtOf(w, h, 0, false); this.rtC = rtOf(w, h, 0, false);
    this.U = {
      tScene: { value: this.rt.texture }, uRes: { value: new THREE.Vector2(w, h) }, uTime: { value: 0 },
      uVig: { value: 0 }, uVigTilt: { value: 0 }, uVigRadius: { value: .5 }, uVigSoft: { value: .7 }, uVigColor: { value: new THREE.Color(0, 0, 0) },
      uGrain: { value: 0 }, uGrainSize: { value: 1 }, uTilt: { value: 0 }, uTiltCenter: { value: .5 }, uTiltWidth: { value: .2 },
      uZoomBlur: { value: 0 }, uZoomCenter: { value: new THREE.Vector2(.5, .5) },
      uSat: { value: 1 }, uContrast: { value: 1 }, uBright: { value: 0 }, uExposure: { value: 1 }, uTint: { value: new THREE.Color(1, 1, 1) }, uTintAmt: { value: 0 },
      uSpot: { value: new THREE.Vector4(960, 540, 300, 200) }, uSpotAmt: { value: new THREE.Vector2(0, 0) },
      uFade: { value: new THREE.Vector4(0, 0, 0, 0) }, uFxaa: { value: 0 },
    };
    this.mat = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader: VERT, fragmentShader: FRAG, uniforms: this.U, depthTest: false, depthWrite: false });
    this.quad = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), this.mat);
    this.scene = new THREE.Scene(); this.scene.add(this.quad);
    this.cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    this.motionPass = pass(MOTION, { tSrc: { value: null }, uRes: { value: new THREE.Vector2(w, h) }, uMa: { value: new THREE.Matrix3() }, uMb: { value: new THREE.Matrix3() }, uTaps: { value: 8 } });
    this.gaussPass = pass(GAUSS, { tSrc: { value: null }, uRes: { value: new THREE.Vector2(w, h) }, uDir: { value: new THREE.Vector2(1, 0) }, uSigma: { value: 1 } });
    this.motion = null;                 // {a: Matrix3, b: Matrix3, len: px} set by core per frame (camera velocity)
    // temporal layer samples (fix-camtext): rtS = one sample of the non-map layers on transparent, rtAcc = their average
    const ext = renderer.extensions, hf = ext && (ext.has('EXT_color_buffer_float') || ext.has('EXT_color_buffer_half_float'));
    this.rtS = rtOf(w, h, 0, true);
    this.rtAcc = new THREE.WebGLRenderTarget(w, h, { type: hf ? THREE.HalfFloatType : THREE.UnsignedByteType, depthBuffer: false });
    this.rtAcc.texture.colorSpace = THREE.NoColorSpace;
    this.accPass = pass(ACC, { tSrc: { value: this.rtS.texture }, uW: { value: 1 } });
    Object.assign(this.accPass.mat, { transparent: true, blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.OneFactor,
      blendDst: THREE.OneFactor, blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneFactor });
    this.compPass = pass(COMP, { tMap: { value: null }, tAcc: { value: this.rtAcc.texture } });
    this.accN = 0;
    this.base = Object.assign({}, POST_DEFAULTS);
    this.reset();
  }
  setBase(o) { Object.assign(this.base, o || {}); }
  // scene layers: 'map' (renderOrder <= -10: world quads / 3D patch), 'top' (multiply / renderOrder >= 1e5: parchment) and
  // 'layer' (everything else: stickers, characters, clouds, map-layer canvases, meshes). Runs fn with only `cls` visible.
  static layerOf(o) {
    if (o.renderOrder <= -10) return 'map';
    const m = o.material;
    if (o.renderOrder >= 1e5 || (m && (m.blending === THREE.MultiplyBlending || (m.blending === THREE.CustomBlending && (m.blendSrc === THREE.DstColorFactor || m.blendDst === THREE.SrcColorFactor))))) return 'top';
    return 'layer';
  }
  only(scene, cls, fn) {
    const saved = scene.children.map(o => o.visible);
    scene.children.forEach(o => { if (o.visible && Post.layerOf(o) !== cls) o.visible = false; });
    try { fn(); } finally { scene.children.forEach((o, i) => { o.visible = saved[i]; }); }
  }
  // separable gaussian of src into the spare targets (rtB / rtC; src = rt, rtB or rtC); returns the result target
  defocus(src, sig) {
    const r = this.renderer, G = this.gaussPass, A = src === this.rtB ? this.rtC : this.rtB, B = A === this.rtB ? (src === this.rtC ? this.rt : this.rtC) : (src === this.rtB ? this.rt : this.rtB);
    G.U.uSigma.value = sig; G.U.tSrc.value = src.texture; G.U.uDir.value.set(1, 0); r.setRenderTarget(A); r.render(G.sc, this.cam);
    G.U.tSrc.value = A.texture; G.U.uDir.value.set(0, 1); r.setRenderTarget(B); r.render(G.sc, this.cam);
    return B;
  }
  // K temporal samples of the non-map layers (core: sampleBegin, K x (device pass at t_k + sampleAdd), then render)
  sampleBegin() {
    const r = this.renderer, c = r.getClearColor(new THREE.Color()), a = r.getClearAlpha();
    r.setClearColor(0x000000, 0); r.setRenderTarget(this.rtAcc); r.clear(true, false, false); r.setClearColor(c, a);
    this.accN = 0;
  }
  sampleAdd(scene, camera, w) {
    const r = this.renderer, c = r.getClearColor(new THREE.Color()), a = r.getClearAlpha(), ac = r.autoClear;
    try {
      r.setClearColor(0x000000, 0); r.setRenderTarget(this.rtS); r.clear();
      r.autoClear = false; this.only(scene, 'layer', () => r.render(scene, camera));
      const P = this.accPass; P.U.uW.value = w; r.setRenderTarget(this.rtAcc); r.render(P.sc, this.cam);   // additive, no clear
    } finally { r.autoClear = ac; r.setClearColor(c, a); }
    this.accN++;
  }
  // per frame: start from the base look; devices change this.p (e.g. vignette darkens in tense beats)
  reset() { this.p = JSON.parse(JSON.stringify(this.base)); this.motion = null; }
  apply(t, pxScale) {
    const p = this.p, U = this.U;
    U.uFxaa.value = p.fxaa === 'auto' ? (this.auto3d ? 1 : 0) : (p.fxaa ? 1 : 0);
    U.uTime.value = Math.round(t * 30) / 30; U.uVig.value = p.vignette; U.uVigTilt.value = p.vignette_tilt ?? 0; U.uVigRadius.value = p.vignette_radius; U.uVigSoft.value = p.vignette_soft;
    U.uVigColor.value.setRGB(...rgb(p.vignette_color)); U.uGrain.value = p.grain; U.uGrainSize.value = Math.max(1, p.grain_size * pxScale);
    U.uTilt.value = p.tilt * pxScale; U.uTiltCenter.value = p.tilt_center; U.uTiltWidth.value = p.tilt_width;
    U.uZoomBlur.value = p.zoom_blur; U.uZoomCenter.value.set(p.zoom_center[0], p.zoom_center[1]);
    U.uSat.value = p.sat; U.uContrast.value = p.contrast; U.uBright.value = p.bright; U.uExposure.value = p.exposure ?? 1;
    U.uTint.value.setRGB(...rgb(p.tint)); U.uTintAmt.value = p.tint_amt;
    const sp = p.spotlight;
    if (sp && (sp.amt ?? 0.35) > 0) { U.uSpot.value.set(sp.x ?? 960, sp.y ?? 540, sp.r ?? 300, sp.soft ?? 160); U.uSpotAmt.value.set(sp.amt ?? 0.35, 1); }
    else U.uSpotAmt.value.set(0, 0);
    const fc = rgb(p.fade_color); U.uFade.value.set(fc[0], fc[1], fc[2], p.fade);
  }
  render(scene, camera, t, pxScale) {
    const r = this.renderer, p = this.p, acc = this.accN > 0;
    r.setRenderTarget(this.rt); r.clear();
    if (acc) this.only(scene, 'map', () => r.render(scene, camera)); else r.render(scene, camera);
    let src = this.rt;
    const m = this.motion, mb = (p.motion_blur ?? 1);
    if (m && mb > 0 && m.len * mb > 1.0) {             // camera motion blur along the rigid map motion (shutter segment)
      const P = this.motionPass;
      P.U.tSrc.value = src.texture; P.U.uTaps.value = Math.min(40, Math.max(4, Math.ceil(m.len * mb / 2.5)));
      P.U.uMa.value.copy(m.lerp(0.5 - 0.5 * mb)); P.U.uMb.value.copy(m.lerp(0.5 + 0.5 * mb));
      r.setRenderTarget(this.rtB); r.render(P.sc, this.cam); src = this.rtB;
    }
    const sig = (p.defocus || 0) * pxScale, mapOnly = acc && p.map_blur_only;
    if (mapOnly && sig > 0.4) src = this.defocus(src, sig);       // rack focus: the map blurs, the stickers on it stay sharp
    if (acc) {                                         // averaged layer samples over the map, then the multiply 'top' layers
      const C = this.compPass, dst = src === this.rtB ? this.rtC : this.rtB;
      C.U.tMap.value = src.texture; r.setRenderTarget(dst); r.render(C.sc, this.cam);
      const ac = r.autoClear; r.autoClear = false;
      try { this.only(scene, 'top', () => r.render(scene, camera)); } finally { r.autoClear = ac; }
      src = dst; this.accN = 0;
    }
    if (!mapOnly && sig > 0.4) src = this.defocus(src, sig);      // full-frame defocus of the GL layers (whips)
    this.U.tScene.value = src.texture;
    this.apply(t, pxScale);
    r.setRenderTarget(null); r.render(this.scene, this.cam);
  }
}

// 2D overlay canvas in logical 1920x1080 units (scaled to the real viewport)
export class Overlay {
  constructor(canvas, W = 1920, H = 1080) {
    this.canvas = canvas; this.W = W; this.H = H;
    this.ctx = canvas.getContext('2d');
    this.resize(canvas.width / W);
  }
  resize(s) { this.s = s; }
  begin() { const c = this.ctx; c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, this.canvas.width, this.canvas.height); c.setTransform(this.s, 0, 0, this.s, 0, 0); }
}
