// logointro/js/core.js — the WebGL2 logo-intro engine: HDR scene → motion blur → bloom → filmic finish.
// Page contract (render.py): await window.LI.ready; then LI.frame(t) draws the frame at time t (seconds).
// Everything is a pure function of t (no state between frames): any frame can be drawn in any order.
"use strict";

const LI = (() => {
  const W = 1920, H = 1080;
  const cv = document.getElementById("c");
  cv.width = W; cv.height = H;
  const gl = cv.getContext("webgl2", { preserveDrawingBuffer: true, antialias: false, premultipliedAlpha: false, alpha: true });
  if (!gl) throw new Error("no webgl2");
  if (!gl.getExtension("EXT_color_buffer_float")) throw new Error("no EXT_color_buffer_float");
  gl.getExtension("OES_texture_float_linear");

  const S = window.SCENE;                 // from render.py: brand, logo meta, variant params
  const M = S.meta;

  // ── shaders ─────────────────────────────────────────────────────────────────────────────────────────────────────
  const VS = `#version 300 es
  layout(location=0) in vec2 aP; out vec2 vUV;
  void main(){ vUV = aP*0.5+0.5; gl_Position = vec4(aP,0.,1.); }`;

  function compile(type, src) {
    const s = gl.createShader(type);
    gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
      const log = gl.getShaderInfoLog(s);
      const lines = src.split("\n").map((l, i) => (i + 1) + ": " + l).join("\n");
      throw new Error("shader: " + log + "\n" + lines.slice(0, 20000));
    }
    return s;
  }
  const progs = {};
  function program(name, fs, vs) {
    if (progs[name]) return progs[name];
    const p = gl.createProgram();
    gl.attachShader(p, compile(gl.VERTEX_SHADER, vs ? ("#version 300 es\nprecision highp float;\nprecision highp int;\n" + GLSL_COMMON + "\n" + vs) : VS));
    gl.attachShader(p, compile(gl.FRAGMENT_SHADER, "#version 300 es\nprecision highp float;\nprecision highp int;\n" + GLSL_COMMON + "\n" + fs));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error("link " + name + ": " + gl.getProgramInfoLog(p));
    p.u = {};
    const n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
    for (let i = 0; i < n; i++) {
      const info = gl.getActiveUniform(p, i);
      p.u[info.name.replace(/\[0\]$/, "")] = gl.getUniformLocation(p, info.name);
    }
    p.attr = gl.getAttribLocation(p, "aP");
    progs[name] = p;
    return p;
  }

  // fullscreen triangle
  const tri = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, tri);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const vaoTri = gl.createVertexArray();
  gl.bindVertexArray(vaoTri);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.bindVertexArray(null);

  // ── textures / FBOs ─────────────────────────────────────────────────────────────────────────────────────────────
  function fbo(w, h, fmt) {
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texImage2D(gl.TEXTURE_2D, 0, fmt || gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, null);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    const f = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, f);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
    const st = gl.checkFramebufferStatus(gl.FRAMEBUFFER);
    if (st !== gl.FRAMEBUFFER_COMPLETE) throw new Error("fbo incomplete " + st);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    return { tex: t, fb: f, w, h };
  }
  function texFromImage(img, opts) {
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, img);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    const mip = !(opts && opts.nomip);
    if (mip) gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, mip ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, (opts && opts.nearest) ? gl.NEAREST : gl.LINEAR);
    const wrap = (opts && opts.repeat) ? gl.REPEAT : gl.CLAMP_TO_EDGE;
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, wrap);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, wrap);
    return t;
  }
  function texF16(buf, w, h, filter) {
    // RGBA16F from raw little-endian float16 (rows top→bottom; flipped here so v=0 is the bottom like images)
    const src = new Uint16Array(buf);
    const flip = new Uint16Array(src.length);
    const row = w * 4;
    for (let y = 0; y < h; y++) flip.set(src.subarray(y * row, (y + 1) * row), (h - 1 - y) * row);
    const t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, flip);
    const f = filter === "nearest" ? gl.NEAREST : gl.LINEAR;
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, f);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, f);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    return t;
  }
  function loadImage(url) {
    return new Promise((res, rej) => { const im = new Image(); im.onload = () => res(im); im.onerror = () => rej(new Error("image " + url)); im.src = url; });
  }

  const T = {};                               // named textures
  const F = {
    scene: fbo(W, H), accum: fbo(W, H), tmp: fbo(W, H), tmp2: fbo(W, H),
    bloom: [], half: fbo(W / 2, H / 2), half2: fbo(W / 2, H / 2),
  };
  { let w = W / 2, h = H / 2; for (let i = 0; i < 7; i++) { F.bloom.push(fbo(Math.max(2, Math.round(w)), Math.max(2, Math.round(h)))); w /= 2; h /= 2; } }

  // ── drawing helpers ─────────────────────────────────────────────────────────────────────────────────────────────
  let texUnit = 0;
  function bindTarget(t) {
    if (t) { gl.bindFramebuffer(gl.FRAMEBUFFER, t.fb); gl.viewport(0, 0, t.w, t.h); }
    else { gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, W, H); }
  }
  function setU(p, name, v) {
    const loc = p.u[name];
    if (loc === undefined || loc === null) return;
    if (v && v.tex !== undefined) v = v.tex;                      // an fbo
    if (v instanceof WebGLTexture) {
      gl.activeTexture(gl.TEXTURE0 + texUnit); gl.bindTexture(gl.TEXTURE_2D, v); gl.uniform1i(loc, texUnit); texUnit++;
    } else if (typeof v === "number") gl.uniform1f(loc, v);
    else if (typeof v === "boolean") gl.uniform1f(loc, v ? 1 : 0);
    else if (Array.isArray(v) || v instanceof Float32Array) {
      if (v.length === 2) gl.uniform2fv(loc, v); else if (v.length === 3) gl.uniform3fv(loc, v);
      else if (v.length === 4) gl.uniform4fv(loc, v); else gl.uniform1fv(loc, v);
    } else if (v && v.vec) { // {vec:n, data:[...]} arrays of vecN
      if (v.vec === 2) gl.uniform2fv(loc, v.data); else if (v.vec === 3) gl.uniform3fv(loc, v.data); else gl.uniform4fv(loc, v.data);
    }
  }
  function commonU(p, extra) {
    setU(p, "uRes", [W, H]);
    setU(p, "uSeed", S.seed || 1);
    setU(p, "uFieldBox", [M.box_w, M.box_h]);
    setU(p, "uAspectLogo", M.aspect);
    if (T.field) setU(p, "uField", T.field);
    if (T.field2) setU(p, "uField2", T.field2);
    if (T.logo) setU(p, "uLogo", T.logo);
    if (T.comps) setU(p, "uComps", T.comps);
    if (T.noise) setU(p, "uNoise", T.noise);
    for (const k in (extra || {})) setU(p, k, extra[k]);
  }
  // draw a fullscreen pass: pass(progName, fragSrc, uniforms, target, blend)
  function pass(name, fs, u, target, blend) {
    const p = program(name, fs);
    gl.useProgram(p);
    texUnit = 0;
    bindTarget(target);
    commonU(p, u);
    if (blend === "add") { gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); }
    else if (blend === "over") { gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); }
    else gl.disable(gl.BLEND);
    gl.bindVertexArray(vaoTri);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.bindVertexArray(null);
    gl.disable(gl.BLEND);
  }
  // instanced quads (particles, orbs, streaks): vs gets aP (corner -1..1) + gl_InstanceID
  function quads(name, vs, fs, n, u, target, blend) {
    const p = program(name, fs, vs);
    gl.useProgram(p);
    texUnit = 0;
    bindTarget(target);
    commonU(p, u);
    gl.enable(gl.BLEND);
    if (blend === "over") gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); else gl.blendFunc(gl.ONE, gl.ONE);
    gl.bindVertexArray(vaoQuad);
    gl.drawArraysInstanced(gl.TRIANGLES, 0, 6, n);
    gl.bindVertexArray(null);
    gl.disable(gl.BLEND);
  }
  const quadBuf = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, quadBuf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, 1, 1, -1, -1, 1, 1, -1, 1]), gl.STATIC_DRAW);
  const vaoQuad = gl.createVertexArray();
  gl.bindVertexArray(vaoQuad);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.bindVertexArray(null);

  function clear(target, c) {
    bindTarget(target);
    gl.clearColor(c ? c[0] : 0, c ? c[1] : 0, c ? c[2] : 0, c ? (c[3] === undefined ? 1 : c[3]) : 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
  }

  // ── post: bloom + finish ────────────────────────────────────────────────────────────────────────────────────────
  const FS_DOWN = `
  in vec2 vUV; out vec4 o; uniform sampler2D uSrc; uniform vec2 uTexel; uniform float uThresh; uniform float uFirst;
  vec3 pre(vec3 c){ if(uFirst<0.5) return c; float l=max(c.r,max(c.g,c.b)); float k=max(0.,l-uThresh)/max(l,1e-4); return c*k; }
  void main(){
    vec2 d=uTexel;
    vec3 a=texture(uSrc,vUV+d*vec2(-1,-1)).rgb, b=texture(uSrc,vUV+d*vec2(1,-1)).rgb, c=texture(uSrc,vUV+d*vec2(-1,1)).rgb, e=texture(uSrc,vUV+d*vec2(1,1)).rgb;
    vec3 m=texture(uSrc,vUV).rgb;
    vec3 s=(pre(a)+pre(b)+pre(c)+pre(e))*0.125+pre(m)*0.5;
    o=vec4(min(s,vec3(64.)),1.);
  }`;
  const FS_UP = `
  in vec2 vUV; out vec4 o; uniform sampler2D uSrc; uniform vec2 uTexel; uniform float uW;
  void main(){
    vec2 d=uTexel;
    vec3 s=texture(uSrc,vUV+d*vec2(-1,0)).rgb+texture(uSrc,vUV+d*vec2(1,0)).rgb+texture(uSrc,vUV+d*vec2(0,-1)).rgb+texture(uSrc,vUV+d*vec2(0,1)).rgb;
    s=s*2.+texture(uSrc,vUV+d*vec2(-1,-1)).rgb+texture(uSrc,vUV+d*vec2(1,-1)).rgb+texture(uSrc,vUV+d*vec2(-1,1)).rgb+texture(uSrc,vUV+d*vec2(1,1)).rgb;
    o=vec4(s/12.*uW,1.);
  }`;
  const FS_FINAL = `
  in vec2 vUV; out vec4 o;
  uniform sampler2D uSrc, uBloom; uniform float uExposure, uBloomAmt, uVignette, uGrain, uCA, uTime, uLetterbox, uFade, uSat, uContrast;
  uniform vec3 uLift, uGain, uFadeColor; uniform float uScan, uWeave;
  vec3 aces(vec3 x){ const float a=2.51,b=0.03,c=2.43,d=0.59,e=0.14; return clamp((x*(a*x+b))/(x*(c*x+d)+e),0.,1.); }
  void main(){
    vec2 uv=vUV;
    if(uWeave>0.){ uv+=vec2(sin(uTime*13.1)*0.0007, cos(uTime*9.7)*0.0009)*uWeave; }
    vec2 cc=uv-0.5;
    vec3 col;
    if(uCA>0.){
      float r2=dot(cc,cc);
      vec2 off=cc*r2*uCA*0.06;
      col=vec3(texture(uSrc,uv+off).r, texture(uSrc,uv).g, texture(uSrc,uv-off).b);
      col+=uBloomAmt*vec3(texture(uBloom,uv+off*1.5).r, texture(uBloom,uv).g, texture(uBloom,uv-off*1.5).b);
    } else {
      col=texture(uSrc,uv).rgb+uBloomAmt*texture(uBloom,uv).rgb;
    }
    col*=exp2(uExposure);
    col=aces(col);
    // grade: lift/gain, saturation, contrast (filmic S around 0.45)
    col=uLift+col*(uGain-uLift);
    float l=dot(col,vec3(0.2126,0.7152,0.0722));
    col=mix(vec3(l),col,uSat);
    col=clamp((col-0.45)*uContrast+0.45,0.,1.);
    float vig=1.-uVignette*smoothstep(0.25,1.05,length(cc*vec2(1.25,1.0))*1.25);
    col*=vig;
    if(uScan>0.){ col*=1.-uScan*0.5*(0.5+0.5*sin(gl_FragCoord.y*3.14159)); }
    col=mix(col,uFadeColor,uFade);
    float g=hash12(gl_FragCoord.xy+fract(uTime*7.31)*vec2(311.,173.))-0.5;
    col+=g*uGrain*(1.0-0.5*l);
    col+= (hash12(gl_FragCoord.xy*1.37+uTime)-0.5)/255.;     // dither
    if(uLetterbox>0.){ float lb=uLetterbox*0.5; if(vUV.y<lb||vUV.y>1.-lb) col=vec3(0.); }
    o=vec4(col,1.);
  }`;
  const FS_COPY = `in vec2 vUV; out vec4 o; uniform sampler2D uSrc; uniform float uW; void main(){ o=vec4(texture(uSrc,vUV).rgb*uW,1.); }`;

  function bloom(src, thresh) {
    let s = src;
    for (let i = 0; i < F.bloom.length; i++) {
      const d = F.bloom[i];
      pass("down", FS_DOWN, { uSrc: s, uTexel: [1 / s.w, 1 / s.h], uThresh: thresh, uFirst: i === 0 ? 1 : 0 }, d);
      s = d;
    }
    for (let i = F.bloom.length - 1; i > 0; i--) {
      const lo = F.bloom[i], hi = F.bloom[i - 1];
      pass("up", FS_UP, { uSrc: lo, uTexel: [1 / lo.w, 1 / lo.h], uW: 1.0 }, hi, "add");
    }
    return F.bloom[0];
  }

  // ── the frame ───────────────────────────────────────────────────────────────────────────────────────────────────
  let V = null;                         // the variant
  const FPS = S.fps || 30;
  function frame(t) {
    const K = Math.max(1, Math.min(32, Math.round(V.samples ? V.samples(t) : 4)));
    const shutter = (V.shutter !== undefined ? V.shutter : 0.5) / FPS;      // 180° shutter
    clear(F.accum, [0, 0, 0, 0]);
    for (let k = 0; k < K; k++) {
      const tk = K === 1 ? t : t + ((k + 0.5) / K - 0.5) * shutter;
      clear(F.scene, [0, 0, 0, 1]);
      V.render(tk, F.scene);
      pass("copy", FS_COPY, { uSrc: F.scene, uW: 1 / K }, F.accum, "add");
    }
    const P = Object.assign({ exposure: 0, bloom: 0.6, thresh: 1.0, vignette: 0.35, grain: 0.035, ca: 0.4, letterbox: 0,
      fade: 0, fadeColor: [0, 0, 0], lift: [0, 0, 0], gain: [1, 1, 1], sat: 1, contrast: 1, scan: 0, weave: 0 }, V.post ? V.post(t) : {});
    const b = bloom(F.accum, P.thresh);
    pass("final", FS_FINAL, { uSrc: F.accum, uBloom: b, uExposure: P.exposure, uBloomAmt: P.bloom, uVignette: P.vignette,
      uGrain: P.grain, uCA: P.ca, uTime: t, uLetterbox: P.letterbox, uFade: P.fade, uFadeColor: P.fadeColor,
      uLift: P.lift, uGain: P.gain, uSat: P.sat, uContrast: P.contrast, uScan: P.scan, uWeave: P.weave }, null);
    gl.finish();
    return K;
  }

  // ── load ────────────────────────────────────────────────────────────────────────────────────────────────────────
  async function load() {
    const base = S.base || "";
    const [logo, comps] = await Promise.all([loadImage(base + "logo.png"), loadImage(base + "comps.png")]);
    T.logo = texFromImage(logo);
    T.comps = texFromImage(comps, { nomip: true, nearest: true });
    const [f1, f2] = await Promise.all([fetch(base + "field.f16").then(r => r.arrayBuffer()), fetch(base + "field2.f16").then(r => r.arrayBuffer())]);
    T.field = texF16(f1, M.field_w, M.field_h);
    T.field2 = texF16(f2, M.field_w, M.field_h);
    if (S.points) {
      const pb = await fetch(base + "points.f32").then(r => r.arrayBuffer());
      const P = new Float32Array(pb);
      const n = M.n_points, side = Math.ceil(Math.sqrt(n));
      const a = new Float32Array(side * side * 4), c = new Float32Array(side * side * 4);
      for (let i = 0; i < n; i++) { a[i * 4] = P[i * 6]; a[i * 4 + 1] = P[i * 6 + 1]; a[i * 4 + 2] = P[i * 6 + 5]; a[i * 4 + 3] = 1;
        c[i * 4] = P[i * 6 + 2]; c[i * 4 + 1] = P[i * 6 + 3]; c[i * 4 + 2] = P[i * 6 + 4]; c[i * 4 + 3] = 1; }
      const mk = (data) => { const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, side, side, 0, gl.RGBA, gl.FLOAT, data);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST); return t; };
      T.points = mk(a); T.pointCols = mk(c); T.pointSide = side;
    }
    for (const a of (S.assets || [])) T["asset_" + a.replace(/\.[a-z0-9]+$/i, "")] = texFromImage(await loadImage(S.origin + "a/" + a));
    if (M.title) { try { T.title = texFromImage(await loadImage(base + "title.png")); } catch (e) { /* no title */ } }
    if (M.line) { try { T.line = texFromImage(await loadImage(base + "line.png")); } catch (e) { /* no line */ } }
    if (M.digits) { try { T.digits = texFromImage(await loadImage(base + "digits.png"), { nomip: true }); } catch (e) { /* no digits */ } }
    if (M.digits) { try { T.osd = texFromImage(await loadImage(base + "osd.png"), { nomip: true }); } catch (e) { /* no osd */ } }
    for (const [k, url] of Object.entries(S.plates || {})) {
      T["plate_" + k] = texFromImage(await loadImage(base + url));
    }
    V = window.VARIANTS[S.variant];
    if (!V) throw new Error("unknown variant " + S.variant);
    if (V.init) await V.init(API);
    return true;
  }

  const API = { gl, W, H, S, M, T, F, pass, quads, clear, fbo, program, bloom, setU, frame, texFromImage, loadImage };
  API.ready = load().then(() => { window.__ready = true; return true; }).catch(e => { window.__error = String(e && e.stack || e); throw e; });
  return API;
})();
window.LI = LI;
