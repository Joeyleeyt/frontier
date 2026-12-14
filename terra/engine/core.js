// TERRA core: boots the page from ?timeline=..., owns the renderer/scene/rig/map/post/overlay and the device list.
// Contract: window.__ready === true after load (window.__error on failure); window.renderFrame(t, {jitter:[dx,dy]})
// -> Promise, deterministic in t (frames may be rendered in any order); window.__sfx = sound cues logged by devices.
// URL: index.html?timeline=/fs/<abs path>.json [&mesh=1536] [&msaa=0] [&t=0]
//
// TIMELINE (paths absolute or relative to the timeline file):
//   {fps, duration, seed, fonts:[{family, src, weight}],
//    world:{skin:'colour'|'sepia', pack, stage, detail, palette:{land|ocean|sepia_land|sepia_ocean: [[v,'#hex'],..]},
//           look:{<map.js LOOK uniform, with or without the u prefix>: value, lightScreen, hazeStartK, hazeRangeK},
//           post:{vignette, vignette_radius, vignette_soft, vignette_color, grain, grain_size, tilt, tilt_center,
//                 tilt_width, zoom_blur, zoom_center, sat, contrast, bright, tint, tint_amt, fade, fade_color, fxaa}},
//    shots:[{id, t, stage, detail, camera:{lon, lat, span_km, pitch, bearing, fov, tz},
//            move:{type:'cut'|'ease'|'pan'|'flyTo'|'push'|'orbit', dur, ease, factor, deg},
//            drift:{zoom, roll, pan:[fx,fy]} | false, terrain:{exag, dur, ease, delay}, shake:{t, dur, amp, roll, freq}}],
//    beats:[{t, device:'<name>', ...device fields}]}
//
// DEVICES: engine/devices/<name>.js exports create(beat, ctx) -> {pre?(t, f), update(t, f), dispose()} (create may be
// async). Every frame: map/post state is reset, pre() of all devices may change the camera state f.cam / map / post,
// the camera is applied, then update() draws (sprites, meshes, overlay2d). update must be a pure function of t.
// ctx: THREE, scene, camera, rig (rig.shakes.push({t,dur,amp,roll,freq})), post (post.p = this frame's post params),
//      map {setFill(key,col,a), setTint(key,col,a), setDarken(key,sat,lum,amt), setFocus(key,a), setOutline(key,col,a,px),
//           setGlow(key,col,a), setSkin(v, inside), setSkinGrey(v), setWipe(cx,cy,r,soft,ring,ringPx,ringAlpha), setExag(e), getExag(),
//           heightAt(lon,lat), setLook(o), uniforms, raw}  (key = shot region id/a3/name or any country a3),
//      overlay2d (CanvasRenderingContext2D in logical 1920x1080 px, cleared every frame), W, H, pxScale,
//      ll2w, w2ll, surface(lon,lat,hM) -> Vector3 on the displaced map, toScreen(v3), project(lon,lat,hM) -> {x,y,visible},
//      pxToSprite(px) (Sprite.scale for sizeAttenuation:false), assets {image(p), texture(p), json(p)}, resolve(p),
//      rnd (seeded per device), ease(name, x), EASE, util (util.js: eo3/eo5/eio3/ei3/eback/ebounce/epop/seg/lerp...),
//      sfx(name, t, db) (deduplicated; written to <out>.sfx.json), timeline, fps, seed.
import * as THREE from 'three';
import * as U from './util.js';
import { TerraMap } from './map.js';
import { Rig, applyState, CAMERA_DEVICES } from './camera.js';
import { Post, Overlay } from './post.js';
import * as SH from './shutter.js';

const Q = new URLSearchParams(location.search);
const W = 1920, H = 1080;

function resolver(base) {
  // absolute filesystem paths go through the server's /fs/ route; anything else is relative to the timeline
  return p => {
    if (!p) return p;
    if (/^(https?:|data:|blob:)/.test(p)) return p;
    if (p.startsWith('/fs/')) return p;
    if (p.startsWith('/') || p.startsWith('~')) return '/fs' + (p.startsWith('~') ? '/~' + p.slice(1) : p);
    return new URL(p, base).href;
  };
}

class Assets {
  constructor(resolve) { this.resolve = resolve; this.cache = new Map(); }
  image(p) {
    const url = this.resolve(p);
    if (!this.cache.has('i' + url)) this.cache.set('i' + url, (async () => { const im = new Image(); im.src = url; await im.decode(); return im; })());
    return this.cache.get('i' + url);
  }
  async texture(p) {
    const url = this.resolve(p);
    if (!this.cache.has('t' + url)) this.cache.set('t' + url, this.image(p).then(im => {
      const t = new THREE.Texture(im); t.colorSpace = THREE.NoColorSpace; t.anisotropy = 8; t.needsUpdate = true; return t;
    }));
    return this.cache.get('t' + url);
  }
  async json(p) { return await (await fetch(this.resolve(p))).json(); }
}

async function boot() {
  const tlUrl = Q.get('timeline');
  if (!tlUrl) throw new Error('no ?timeline=');
  const tlAbs = new URL(tlUrl.startsWith('/') && !tlUrl.startsWith('/fs/') ? '/fs' + tlUrl : tlUrl, location.href).href;
  const timeline = await (await fetch(tlAbs)).json();
  const resolve = resolver(tlAbs);
  const vw = window.innerWidth || W, vh = window.innerHeight || H, pxScale = vw / W;

  const canvas = document.getElementById('gl');
  canvas.width = vw; canvas.height = vh;
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
  THREE.ColorManagement.enabled = false;
  renderer.outputColorSpace = THREE.LinearSRGBColorSpace;      // display values end to end (see mapshader.js)
  renderer.setPixelRatio(1); renderer.setSize(vw, vh, false);
  renderer.setClearColor(0x4885ce, 1);
  // a shader that fails to compile must fail the render, not produce blank frames
  renderer.debug.onShaderError = (g, prog, vs, fs) => {
    const log = [g.getProgramInfoLog(prog), g.getShaderInfoLog(vs), g.getShaderInfoLog(fs)].filter(Boolean).join('\n');
    console.error('TERRA shader error: ' + log);
    window.__error = window.__error || ('shader error: ' + log.slice(0, 1500));
  };
  const gl = renderer.getContext();
  const dbg = gl.getExtension('WEBGL_debug_renderer_info');
  const gpu = dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : 'unknown';
  if (!gl.getExtension('EXT_color_buffer_half_float') && !gl.getExtension('EXT_color_buffer_float')) console.warn('no half-float render targets');

  // fonts for the 2D overlay: timeline.fonts = [{family, src, weight?, style?}] (paths like packs)
  // + the TERRA type voices (STYLE_BIBLE 12) unless the timeline already names that family/weight (camtext)
  const FD = '~/Desktop/Frontier/terra/assets/fonts/', have = new Set((timeline.fonts || []).map(f => `${f.family}|${f.weight || 'normal'}`));
  const defFonts = [['Montserrat', 'Montserrat-Black.ttf', 900], ['Montserrat', 'Montserrat-ExtraBold.ttf', 800], ['Caveat', 'Caveat.ttf', '400 700'],
    ['Oswald', 'Oswald-Bold.ttf', 700], ['Cinzel', 'Cinzel.ttf', '400 900']].filter(([f, , w]) => !have.has(`${f}|${w}`)).map(([family, file, weight]) => ({ family, src: FD + file, weight }));
  for (const f of (timeline.fonts || []).concat(timeline.default_fonts === false ? [] : defFonts)) {
    try { const ff = new FontFace(f.family, `url(${resolve(f.src)})`, { weight: String(f.weight || 'normal'), style: f.style || 'normal' }); await ff.load(); document.fonts.add(ff); }
    catch (e) { console.warn(`font ${f.family}: ${e}`); }
  }
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(32, vw / vh, 0.01, 1e4);
  const map = new TerraMap(renderer, scene);
  map.setPatchN(Q.get('mesh') ? +Q.get('mesh') : (/swiftshader/i.test(gpu) ? 1024 : 1536));
  const world = timeline.world || {};
  if (world.palette) map.setPalette(world.palette);
  if (world.look) map.setLook(world.look, true);
  await map.setWorld(resolve(world.pack || 'packs/world'));
  const rig = new Rig(timeline);
  const post = new Post(renderer, vw, vh, Q.get('msaa') ? +Q.get('msaa') : 0);
  post.setBase(world.post);
  const ocv = document.getElementById('ov'); ocv.width = vw; ocv.height = vh;
  const overlay = new Overlay(ocv, W, H);
  const skinOf = s => (s === 'sepia' ? 1 : typeof s === 'number' ? s : 0);

  // effective stage / detail pack per shot (sticky until a shot changes it) and when each run started (fade-in)
  const shots = rig.shots;
  const slots = {};
  for (const key of ['stage', 'detail']) {
    const of = [], run = [];
    for (let i = 0; i < shots.length; i++) {
      const s = shots[i][key] !== undefined ? shots[i][key] : (i ? of[i - 1] : (world[key] ?? null));
      of[i] = s ? resolve(s) : null;
      run[i] = i && of[i] === of[i - 1] ? run[i - 1] : (i ? shots[i].t : -1e9);
    }
    slots[key] = { of, run };
  }
  if (shots.length && slots.stage.of[0]) await map.setStage(slots.stage.of[0]);
  if (shots.length && slots.detail.of[0]) await map.setDetail(slots.detail.of[0]);
  const baseOf = u => (u ? u.replace(/manifest\.json$/, '').replace(/\/?$/, '/') : null);

  // ---- devices ----
  const sfx = [], sfxKeys = new Set();
  const logSfx = (name, t, db = 0) => { const k = `${name}@${(+t).toFixed(3)}`; if (!sfxKeys.has(k)) { sfxKeys.add(k); sfx.push({ name, t: +(+t).toFixed(3), db }); } };
  const ctxBase = {
    THREE, scene, camera, rig, post, timeline, fps: timeline.fps || 30, seed: timeline.seed ?? 7, W, H, pxScale,
    overlay2d: overlay.ctx, overlay, ll2w: U.ll2w, w2ll: U.w2ll, util: U, ease: U.ease, EASE: U.EASE,
    assets: new Assets(resolve), resolve, sfx: logSfx,
    map: {
      setFill: (k, c, a) => map.setFill(k, c, a), setGlow: (k, c, a) => map.setGlow(k, c, a),
      setOutline: (k, c, a, px) => map.setOutline(k, c, a, px), setTint: (k, c, a) => map.setTint(k, c, a),
      setDarken: (k, sat, lum, amt) => map.setDarken(k, sat, lum, amt), setFocus: (k, a) => map.setFocus(k, a),
      setSkin: (v, inside) => map.setSkin(v, inside), setSkinGrey: v => map.setSkinGrey(v),
      setWipe: (...a) => map.setWipe(...a), setExag: e => map.setExag(e), getExag: () => map.uniforms.uExag.value,
      heightAt: (lon, lat) => map.heightAt(lon, lat), setLook: o => map.setLook(o), uniforms: map.uniforms, raw: map,
    },
    // world position of lon/lat on the (displaced) surface, + hM metres above it
    surface(lon, lat, hM = 0) { const p = U.ll2w(lon, lat); return new THREE.Vector3(p.x, p.y, map.heightAt(lon, lat) + hM * U.unitsPerMetre(lat)); },
    // logical screen px (1920x1080, y down) of a world point; .visible false when behind the camera
    toScreen(v) { const q = v.clone().project(camera); return { x: (q.x + 1) / 2 * W, y: (1 - q.y) / 2 * H, z: q.z, visible: q.z > -1 && q.z < 1 }; },
    project(lon, lat, hM = 0) { return this.toScreen(this.surface(lon, lat, hM)); },
    // Sprite.scale for a size in logical px when sizeAttenuation = false
    pxToSprite(px) { return px / H * 2 * Math.tan(camera.fov * Math.PI / 360); },
  };
  const devices = [];
  // beats + track entries that carry devices (camtext): tracks.camera {move} (module optional), tracks.skin {device},
  // tracks.mood {mood} -> amb_vignette_mood. Camera parts of all of them are read by the Rig (camera.js).
  const tr = timeline.tracks || {}, nb = (timeline.beats || []).length;
  const trackBeats = [].concat((tr.camera || []).map(c => Object.assign({ _opt: true }, c, { device: c.move || c.device })),
    (tr.skin || []).filter(s => s.device), (tr.mood || []).map(m => Object.assign({ device: 'amb_vignette_mood' }, m)));
  const beats = (timeline.beats || []).concat(trackBeats).map((b, i) => Object.assign({ _i: i }, b))
    .map(b => (b._i >= nb && CAMERA_DEVICES.has(b.device) ? Object.assign(b, { _opt: true }) : b)).sort((a, b) => a.t - b.t || a._i - b._i);
  const mods = {};
  for (const b of beats) {
    const name = String(b.device || '').replace(/[^a-z0-9_]/gi, '');
    if (!name) continue;
    try { mods[name] = mods[name] || await import(`./devices/${name}.js`); }
    catch (e) { if (!b._opt && !CAMERA_DEVICES.has(name)) console.warn(`device '${name}' missing: ${e.message}`); continue; }
    const ctx = Object.assign(Object.create(ctxBase), { rnd: U.makeRnd(U.hashSeed(ctxBase.seed, `${name}:${b._i}:${b.t}`)) });
    try { const d = await mods[name].create(b, ctx); if (d) devices.push({ beat: b, d, screen: SH.isScreen(name, b, d) }); }
    catch (e) { console.warn(`device '${name}' at ${b.t}: ${e.stack || e}`); }
  }

  async function syncPacks(i, t) {
    let changed = false;
    for (const [key, setter, cur] of [['stage', 'setStage', () => map.stage], ['detail', 'setDetail', () => map.detail]]) {
      const want = slots[key].of[i] ?? null;
      if ((cur() ? cur().base : null) !== baseOf(want)) { await map[setter](want); changed = true; }
      const rs = slots[key].run[i];
      map[key + 'Presence'] = rs < -1e8 ? 1 : U.sstep((t - rs) / 0.5);
    }
    if (changed) {        // keep world + the packs in use + at most 2 spare in memory
      const keep = new Set(map.active.map(p => p.base)), urls = Object.keys(map.packs);
      let spare = urls.length - keep.size;
      for (const u of urls) { const p = await map.packs[u]; if (!keep.has(p.base) && spare > 2) { p.dispose(); delete map.packs[u]; spare--; } }
    }
  }
  let busy = Promise.resolve();
  // one device pass at time tt (fix-camtext, shutter.js): resets, pre, camera, update, late. SCREEN devices (HUD, cards,
  // headlines, counters, screen FX) see the frame-centre time tf, so render.py's shutter sub-frames never accumulate them;
  // mode 'sample' (temporal layer samples) leaves them out. SH.REC.dev tags the drawImage calls for the motion probe.
  function stage(tt, tf, opts, mode) {
    map.resetFrame(); post.reset(); overlay.begin();
    const cs = rig.state(tt);
    map.viewSpanKm = cs.span_km;                     // mapdepth: zoom-aware 3D exaggeration (map.js setExag)
    map.setSkin(skinOf(world.skin)); map.setExag(rig.exag(tt));
    const fctx = { t: tt, tf, cam: cs }, skip = v => mode === 'sample' && v.screen, T = v => (v.screen ? tf : tt);
    devices.forEach((v, k) => { if (v.d.pre && !skip(v)) { SH.REC.dev = k; v.d.pre(T(v), fctx); } });
    const cam = applyState(camera, cs, vw / vh, (cs.tz || 0) * U.unitsPerMetre(cs.lat) * map.uniforms.uExag.value);
    const j = opts.jitter;
    if (j && (j[0] || j[1])) camera.setViewOffset(vw, vh, j[0], j[1], vw, vh); else camera.clearViewOffset();
    devices.forEach((v, k) => { if (!skip(v)) { SH.REC.dev = k; v.d.update(T(v), fctx); } });
    devices.forEach((v, k) => { if (v.d.late && !skip(v)) { SH.REC.dev = k; v.d.late(T(v), fctx); } });   // after every update: fill fades, flashes
    return { cs, cam };
  }
  const probe = new SH.Probe({ stage, scene, camera, post, rig, overlayCanvas: ocv, vw, vh, pxScale, fps: timeline.fps || 30 });
  // opts.jitter = [dx, dy] sub-pixel frustum offset (render.py jitters the SHUTTER sub-frames -> supersampled AA);
  // opts.shutter (sub-frames per video frame, default 3 with a jitter), opts.angle (deg, 180), opts.frame_t (frame centre),
  // opts.samples (force the temporal layer samples; default = the motion probe, 1 on most frames)
  async function renderFrame(t, opts = {}) {
    await busy;
    const i = rig.shotIndex(t);
    busy = syncPacks(i, t); await busy;
    const j = opts.jitter, fps = timeline.fps || 30, shutter = opts.shutter || (j && (j[0] || j[1]) ? 3 : 1);
    const tf = SH.frameTime(t, fps, shutter, opts), win = (opts.angle ?? 180) / 360 / fps / shutter;   // this sub-frame's shutter slice
    const S = opts.samples != null ? { K: opts.samples, sep: false, mb: 1 } : probe.samples(t, tf, win, shutter), K = S.K;
    if (K > 1 || S.sep) {                             // sprites moving on their own: K samples of the non-map layers in the slice
      post.sampleBegin();
      for (let k = 0; k < K; k++) { stage(t + ((k + 0.5) / K - 0.5) * win * S.mb, tf, opts, 'sample'); post.sampleAdd(scene, camera, 1 / K); }
    }
    const { cs, cam } = stage(t, tf, opts);
    // camera motion blur for the post pass: rigid map motion over this (sub-)frame's share of a 180 deg shutter
    post.motion = rig.motionAffine(t, win, vw, vh);
    map.update(camera, pxScale, vh, cs.bearing, cam.d);
    post.auto3d = map.uniforms.uExag.value > 0;
    post.render(scene, camera, t, pxScale);
    window.__lastSamples = K; window.__probe = probe;
    return true;
  }

  window.renderFrame = renderFrame;
  // profiling: average ms of n synchronous renders at t (forces the GPU to finish with a 1-px readback)
  window.__bench = async (t, n = 10) => {
    const px = new Uint8Array(4), g = renderer.getContext();
    await renderFrame(t); g.readPixels(0, 0, 1, 1, g.RGBA, g.UNSIGNED_BYTE, px);
    const t0 = performance.now();
    for (let i = 0; i < n; i++) { await renderFrame(t + i * 1e-4); g.readPixels(0, 0, 1, 1, g.RGBA, g.UNSIGNED_BYTE, px); }
    return (performance.now() - t0) / n;
  };
  window.__sfx = sfx;
  window.__camSpeed = t => rig.speed(t, timeline.fps || 30);     // per-frame change; render.py: > 0.017 -> more sub-frames
  window.__terra = { THREE, renderer, scene, camera, map, rig, post, overlay, devices, timeline, gpu, U };
  window.__info = () => ({ gpu, w: vw, h: vh, devices: devices.length, shots: shots.length, duration: timeline.duration, fps: timeline.fps || 30 });
  await renderFrame(+(Q.get('t') || 0));
  if (window.__error) throw new Error(window.__error);
  window.__ready = true;
}

boot().catch(e => { console.error(e); window.__error = String(e && e.stack || e); });
