// TERRA map: texture packs (world + stage + detail), the decode pre-pass, the map ShaderMaterial and meshes.
//
// PACK FORMAT = terra/data.py (manifest.json + PNGs, one Web Mercator grid, PNG row 0 = north edge):
//   manifest: {kind, bbox_world:[x0,y0,x1,y1] (world units) | bbox_lonlat:[w,s,e,n], size:[W,H],
//              files:{color, relief, ids, aux}, relief:{elev_offset: 11000, coast_km}, regions:[{index,id,a3,name}],
//              countries:[a3,...]}
//   color.png RGB land-cover albedo; relief.png RGBA: R*256+G - elev_offset = metres, B coast distance
//   (0..255 -> 0..coast_km, both sides), A land coverage (AA); ids.png R = shot region index, G*256+B = country index;
//   aux.png R lake mask, G rivers, B land borders. relief is loaded unpremultiplied (A = 0 over the sea).
// Region keys: a region's id / a3 / name -> its ids.R index; any country a3 -> column 256 + country index.
import * as THREE from 'three';
import { DECODE_FRAG, QUAD_VERT, MAP_VERT, MAP_FRAG } from './mapshader.js';
import { WORLD, ll2w, rgb, clamp } from './util.js';

const NOCS = THREE.NoColorSpace;

async function bitmap(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`pack file ${url}: HTTP ${r.status}`);
  const blob = await r.blob();
  return await createImageBitmap(blob, { premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
}

function tex(bmp, { nearest = false, mips = true, wrapX = false } = {}) {
  const t = new THREE.Texture(bmp);
  t.flipY = false; t.premultiplyAlpha = false; t.colorSpace = NOCS;
  t.generateMipmaps = !nearest && mips;
  t.minFilter = nearest ? THREE.NearestFilter : (mips ? THREE.LinearMipmapLinearFilter : THREE.LinearFilter);
  t.magFilter = nearest ? THREE.NearestFilter : THREE.LinearFilter;
  t.wrapS = wrapX ? THREE.RepeatWrapping : THREE.ClampToEdgeWrapping; t.wrapT = THREE.ClampToEdgeWrapping;
  t.anisotropy = nearest ? 1 : 8;
  t.needsUpdate = true;
  return t;
}

function normBounds(m) {
  let b = m.bounds || m.bbox;
  if (Array.isArray(b)) b = { west: b[0], south: b[1], east: b[2], north: b[3] };
  if (!b && m.lon && m.lat) b = { west: m.lon[0], east: m.lon[1], south: m.lat[0], north: m.lat[1] };
  return b;
}

// region table: 1024 columns (1..255 shot regions, 256 + c countries) x 8 rows — see mapshader.js
// rows: 0 fill, 1 glow, 2 outline, 3 params (r outline px/16, g hide internal borders, b flat fill = no relief, a set),
// 4 tint, 5 darken, 6 ext (r reveal slot + 1 as a byte, a set)
export const ROW = { fill: 0, glow: 1, outline: 2, params: 3, tint: 4, dark: 5, ext: 6 };
class FillTable {
  constructor() {
    this.W = 1024; this.H = 8;
    this.data = new Uint8Array(this.W * this.H * 4);
    this.dirty = true; this.used = {};
  }
  clear() { if (Object.keys(this.used).length) { this.data.fill(0); this.dirty = true; } this.used = {}; }
  set(col, row, c, a) {
    if (col == null || col < 0 || col >= this.W) return;
    const o = (row * this.W + col) * 4, [r, g, b] = rgb(c);
    this.data[o] = r * 255; this.data[o + 1] = g * 255; this.data[o + 2] = b * 255; this.data[o + 3] = clamp(a) * 255;
    this.dirty = true; if (a > 0) this.used[row] = true;
  }
  // one channel (0..1) of a row, marking the row as set (a = 1) and keeping its other channels
  setCh(col, row, ch, v) {
    if (col == null || col < 0 || col >= this.W) return;
    const o = (row * this.W + col) * 4; this.data[o + ch] = Math.round(clamp(v) * 255); this.data[o + 3] = 255;
    this.dirty = true; this.used[row] = true;
  }
  setByte(col, row, ch, b) {
    if (col == null || col < 0 || col >= this.W) return;
    const o = (row * this.W + col) * 4; this.data[o + ch] = b; this.data[o + 3] = 255; this.dirty = true; this.used[row] = true;
  }
  setRaw(col, row, v4) {
    if (col == null || col < 0 || col >= this.W) return;
    const o = (row * this.W + col) * 4; for (let i = 0; i < 4; i++) this.data[o + i] = clamp(v4[i] || 0) * 255;
    this.dirty = true; this.used[row] = true;
  }
}

export class Pack {
  static async load(url, renderer) {
    const base = url.replace(/manifest\.json$/, '').replace(/\/?$/, '/');
    const m = await (await fetch(base + 'manifest.json')).json();
    const f = Object.assign({ color: 'color.png', relief: 'relief.png', ids: 'ids.png' }, m.files || {});
    const [bc, br, bi, ba] = await Promise.all([bitmap(base + f.color), bitmap(base + f.relief), bitmap(base + f.ids),
      f.aux ? bitmap(base + f.aux) : Promise.resolve(null)]);
    return new Pack(m, bc, br, bi, ba, renderer, base);
  }
  constructor(m, bc, br, bi, ba, renderer, base) {
    this.m = m; this.name = m.name || base; this.base = base;
    if (m.bbox_world) { const [x0, y0, x1, y1] = m.bbox_world; this.box = new THREE.Vector4(x0, y0, x1, y1); }
    else { const b = normBounds(m), p0 = ll2w(b.west, b.south), p1 = ll2w(b.east, b.north); this.box = new THREE.Vector4(p0.x, p0.y, p1.x, p1.y); }
    this.size = new THREE.Vector2(br.width, br.height);
    this.idSize = new THREE.Vector2(bi.width, bi.height);
    this.wrapX = this.box.z - this.box.x >= WORLD - 1e-3;     // whole-world pack: textures repeat across the antimeridian
    this.color = tex(bc, { wrapX: this.wrapX });
    this.relief = tex(br, { wrapX: this.wrapX });              // linear + mips (coast, mask); texelFetch for elevation bytes
    this.ids = tex(bi, { nearest: true });
    this.aux = ba ? tex(ba, { wrapX: this.wrapX }) : new THREE.DataTexture(new Uint8Array(4), 1, 1);
    this.aux.needsUpdate = true;
    const rl = m.relief || {}, el = m.elev || {};
    this.elevScale = el.scale ?? 1;
    this.elevOffset = rl.elev_offset != null ? -rl.elev_offset : (el.offset ?? -11000);
    this.coastKm = rl.coast_km ?? m.coast_km ?? 255;
    this.fill = new FillTable();
    this.keyToCol = {};
    const add = (k, col) => { if (k != null && this.keyToCol[String(k).toUpperCase()] == null) this.keyToCol[String(k).toUpperCase()] = col; };
    // a region that shares pixels with others (data.py overlap classes, 10-12) answers with [own column + its classes]
    for (const r of (m.regions || [])) { const i0 = r.index ?? r.id, i = (r.sub_index && r.sub_index.length) ? [i0, ...r.sub_index] : i0; for (const k of [r.id, r.key, r.a3, r.name]) add(k, i); }
    (m.countries || []).forEach((a3, i) => add(a3, 256 + i + 1));
    // region GROUPS (data.py --group KOREA=KOR+PRK): a key that applies to every member column
    for (const g of (m.groups || [])) {
      const cols = (g.member_index || []).filter(c => c > 0);
      for (const k of [g.id, g.name]) if (k != null && cols.length && this.keyToCol[String(k).toUpperCase()] == null) this.keyToCol[String(k).toUpperCase()] = cols;
    }
    this.terrain = this.decode(renderer);
    this.cpuElev(br);
  }
  decode(renderer) {
    const rt = new THREE.WebGLRenderTarget(this.size.x, this.size.y, {
      type: THREE.HalfFloatType, format: THREE.RGBAFormat, depthBuffer: false,
      minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter, generateMipmaps: true,
    });
    rt.texture.colorSpace = NOCS;
    if (this.wrapX) rt.texture.wrapS = THREE.RepeatWrapping;
    const mat = new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: QUAD_VERT, fragmentShader: DECODE_FRAG,
      uniforms: { tRelief: { value: this.relief }, uSize: { value: this.size }, uBounds: { value: this.box },
        uScale: { value: this.elevScale }, uOffset: { value: this.elevOffset }, uWrapX: { value: this.wrapX ? 1 : 0 } },
      depthTest: false, depthWrite: false,
    });
    const quad = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), mat);
    const sc = new THREE.Scene(); sc.add(quad);
    const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    const prev = renderer.getRenderTarget();
    renderer.setRenderTarget(rt); renderer.render(sc, cam); renderer.setRenderTarget(prev);
    mat.dispose(); quad.geometry.dispose();
    return rt;
  }
  // CPU copy of the elevation (<= 1024 px, nearest) for anchoring sprites on the 3D surface
  cpuElev(bmp) {
    const s = Math.min(1, 1024 / Math.max(bmp.width, bmp.height));
    const w = Math.max(1, Math.round(bmp.width * s)), h = Math.max(1, Math.round(bmp.height * s));
    const cv = new OffscreenCanvas(w, h), cx = cv.getContext('2d', { willReadFrequently: true });
    cx.imageSmoothingEnabled = false; cx.drawImage(bmp, 0, 0, w, h);
    const d = cx.getImageData(0, 0, w, h).data, e = new Float32Array(w * h);
    for (let i = 0; i < w * h; i++) {
      const a = d[i * 4 + 3];
      e[i] = a < 128 ? 0 : Math.max(0, (Math.round(d[i * 4] * 255 / a) * 256 + Math.round(d[i * 4 + 1] * 255 / a)) * this.elevScale + this.elevOffset);
    }
    this.ce = { w, h, e };
  }
  // elevation (m, >= 0 on land, 0 at sea) at world x,y, or null outside
  elevAtW(x, y) {
    const b = this.box, u = (x - b.x) / (b.z - b.x), v = (b.w - y) / (b.w - b.y);
    if (u < 0 || u > 1 || v < 0 || v > 1) return null;
    const { w, h, e } = this.ce, fx = u * w - .5, fy = v * h - .5;
    const x0 = clamp(Math.floor(fx), 0, w - 1), y0 = clamp(Math.floor(fy), 0, h - 1);
    const x1 = Math.min(w - 1, x0 + 1), y1 = Math.min(h - 1, y0 + 1), tx = clamp(fx - x0), ty = clamp(fy - y0);
    const g = (i, j) => e[j * w + i];
    return (g(x0, y0) * (1 - tx) + g(x1, y0) * tx) * (1 - ty) + (g(x0, y1) * (1 - tx) + g(x1, y1) * tx) * ty;
  }
  // table column of a region key (shot region id/a3/name or any country a3), a number = raw column
  // regions.json (world-unit outlines from data.py) -> {regions:[{index,id,polys}], groups:[{id,members,polys}]}
  shapes() {
    if (!this._shapes) this._shapes = fetch(this.base + ((this.m.files || {}).shapes || 'regions.json')).then(r => (r.ok ? r.json() : { regions: [] })).catch(() => ({ regions: [] }));
    return this._shapes;
  }
  colOf(key) {
    if (typeof key === 'number') return key;
    if (key && typeof key === 'object') key = key.a3 ?? key.key ?? key.id ?? key.name;
    return this.keyToCol[String(key).toUpperCase()] ?? null;
  }
  dispose() { for (const t of [this.color, this.relief, this.ids, this.aux]) t.dispose(); this.terrain.dispose(); }
}

// ---------- palettes (stops: [value, colour]); land by elevation m, ocean by sqrt(depth/oceanMax) ----------
// start values from learned/specialists/maplook.md §2 (hillshade-neutral tints sampled from the reference)
export const PALETTE = {
  // colour skin, hillshade-neutral land tint by elevation (m) — tuned on ref t=10.0 / 4.0 / 33.0 class medians
  land: [[0, '#6b9247'], [350, '#829549'], [750, '#a9984e'], [1400, '#b58c57'], [2000, '#9c7550'], [2700, '#8d6d51'],
         [4000, '#937859'], [4700, '#b9a789'], [5300, '#cdbfa5'], [6000, '#e2d9c8']],
  // ocean u = sqrt(depth / 8000): 0 m waterline, 200 m shelf edge (.158), ~1000 m slope (.35), abyss
  ocean: [[0, '#97ccf2'], [.09, '#80b9ea'], [.158, '#7cb4e6'], [.25, '#76a8db'], [.4, '#6599d6'], [.6, '#5492d6'], [1, '#5290d4']],
  sepia_land: [[0, '#a89c71'], [350, '#b5a273'], [800, '#dcc191'], [1500, '#cdb085'], [2500, '#ad9370'], [3800, '#a69070'],
               [4500, '#cdb995'], [5000, '#e8d6b4'], [6000, '#f2e6cb']],
  // sepia ocean: big flat cream shallow seas (Hudson Bay, Campeche) -> khaki-grey abyss #AAA48C (ref t=52-460 mode)
  sepia_ocean: [[0, '#f6e7c4'], [.137, '#efdfbb'], [.177, '#e3d4b3'], [.27, '#c9bca1'], [.43, '#aea78f'], [1, '#a8a189']],
};
const JS_LOOK = new Set(['hazeStartK', 'hazeRangeK', 'exagRefKm', 'exagSpanK', 'exagGainMax', 'exagFadeKm']);   // look keys that are not uniforms
export const LOOK = {   // uniform defaults — tuned side by side against the reference (dev/integrate/LOG.md)
  uLandMaxM: 7000, uOceanMaxM: 8000, uIce: 1.0, uLandSat: 1.0, uLandBright: 1.0,
  uLandSatWorld: 0.7, uLandWorldTint: '#f0edeb', uLandSatK0: 5.0, uLandSatK1: 14.0, uSLandSatWorld: 1.0, uSLandWorldTint: '#ffffff',
  // relief: light from the upper left (az 315, fixed to the SCREEN: core adds the camera bearing), sun 35 deg
  uLightAz: 315, uSunAlt: 35, uShadeZ: 12.0, uShadeRefKm: 1.0, uShadeZoomK: 0.55, uShadeKnee: 3.2, uShadeZoomK2: 0.3, uShadeZBathy: 2.0, uExagShade: 1.0,
  uReliefBlur: 1.6, uReliefBlurKm: 9.6, uReliefBlurNear: 0.2, uReliefNearKm0: 1.2, uReliefNearKm1: 3.0, uSlopeGamma: 0.75, uShadowMin: 0.40, uLitGain: 0.8, uHighlight: 0.15, uSShadowMin: 0.38, uSLitGain: 0.55, uSHighlight: 0.3,
  uCurvK: 0.08, uCurvScale: 150,
  uShadowTint: '#ffe6cc', uSShadowTint: '#e0a070', uShadow3D: '#6f7480', uShadow3DAmt: 1.0, uSat3D: 0.95, uLitTint3D: '#ffb070', uRelief3DKm: 0.35, uShadowMin3D: 0.48, uDispLod: 1.0, uSShadow3D: '#7a5638', uSShadowMin3DK: 0.85,
  // ocean: bathymetry ramp from a blurrier mip + noise; coast = waterline band (px) + halo (km, zoom-aware) + surf/fog
  uBathyShade: 0.0, uBathyBlur: 12.0, uBathyNoise: 0.35, uNoiseAmt: 0.03, uSNoiseAmt: 0.03,
  uHaloKm: 30, uHaloPow: 0.41, uHaloShape: 1.4, uBandW: 4.0,
  uBand: '#b1dcfa', uBandCol: '#ade0ea', uBandAlpha: 0.75, uHaloAlpha: 0.55, uBandLift: 0.0, uSurf: '#e6f2fb', uSurfAlpha: 0.2, uSurfW: 1.4,
  uLake: '#b4dbf5', uSLake: '#f2e6c8', uLakeRim: 0.0, uRiver: '#7f9cb5', uSRiver: '#8c7a58', uRiverAlpha: 0.85,
  uRiverMaxKmPx: 8.0, uRiverGain: 0.8, uRiverPx: 2.0,
  // sepia: cream halo #F4E3C0 (shelf/fog) + #FFFBD5 waterline; no grain (STYLE_BIBLE 5d), faint low-freq stain
  uSHalo: '#fffbd5', uSHalo2: '#f4e3c0', uSHaloAlpha: 0.9, uSBandAlpha: 0.9, uSRim: 0.0,
  uSGrain: 0.0, uSStain: 0.04, uSSat: 1.0, uSWarm: 0.0,
  uBorder: '#ffffff', uBorderAlpha: 0.7, uBorderPx: 3.0, uBorderShadow: 0.25, uSBorder: '#f5ecd8', uSBorderAlpha: 0.75,
  uFillShade: 0.35, uGlowPx: 15, uFeather: 0.06,
  uDebug: 0,
  uHaze: '#b9c2cf', uHazeAmt: 0.5, uHazeStart: 0, uHazeDensity: 0.02, hazeStartK: 0.85, hazeRangeK: 0.9,   // mapdepth 3D: warm orange lit rock, haze only far (ref 5.4)
  // fix-mapdepth 3D plunge (review: 'crumpled foil on a tilted plane'): shading from ~uRelief3DCoarseKm massifs + uFine3D of
  // the fine erosion, heightfield cast shadows, borders x uBorder3D, sepia haze; ZOOM-AWARE exaggeration (JS keys, no
  // uniform): exag x clamp((span_km / exagRefKm)^exagSpanK, 1, exagGainMax) - low ranges framed wide still stand up
  uSHaze: '#eadcbf', uRelief3DCoarseKm: 2.4, uFine3D: 0.2, uCast3D: 0.85, uCast3DSoft: 0.45, uCastStepKm: 1.2, uBorder3D: 0.0, uCastDark: 0.62, uCastTanK: 0.75,
  exagRefKm: 80, exagSpanK: 0.8, exagGainMax: 2.5, exagFadeKm: [250, 700],   // gain tapers back to 1 in wide frames (mid-dive)
};

// LUT texture 1024 x 28: rows 0-23 region tables of the world / stage / detail slots, rows 24-27 colour ramps
function makeLut() {
  const t = new THREE.DataTexture(new Uint8Array(1024 * 28 * 4), 1024, 28, THREE.RGBAFormat, THREE.UnsignedByteType);
  t.minFilter = t.magFilter = THREE.NearestFilter; t.colorSpace = NOCS; t.needsUpdate = true;
  return t;
}
function writeRamps(lut, pal) {
  const W = 1024, data = lut.image.data;
  const rows = [[pal.land, 7000], [pal.sepia_land, 7000], [pal.ocean, 1], [pal.sepia_ocean, 1]];
  rows.forEach(([stops, max], r) => {
    for (let i = 0; i < W; i++) {
      const v = i / (W - 1) * max;
      let k = 0; while (k < stops.length - 2 && stops[k + 1][0] < v) k++;
      const [v0, c0] = stops[k], [v1, c1] = stops[Math.min(k + 1, stops.length - 1)];
      const p = clamp((v - v0) / Math.max(1e-9, v1 - v0)), a = rgb(c0), b = rgb(c1), o = ((24 + r) * W + i) * 4;
      for (let j = 0; j < 3; j++) data[o + j] = Math.round((a[j] + (b[j] - a[j]) * p) * 255);
      data[o + 3] = 255;
    }
  });
  lut.needsUpdate = true;
}

// procedural parchment sheet (STYLE_BIBLE 5d, learned/stills/patch_parchment_overlay_estimate_x4contrast.png):
// grey multiply map, 1.0 = 232/255 (shader x1.1). fix-mapdepth (review: 'creases = hard 1 px zig-zag polylines, no
// mottling'): BLOTCHY mottling 20-160 px (+-3 % centre, +-7 % edges) with darker stain patches, ragged darker L/R edge
// bands, a few SHORT faint branching cracks near the L/R edges (x 2-9 %, 40-180 px, soft), foxing specks, oval ink dots
function paperCanvas(seed = 7) {
  const W = 1920, H = 1080, w = 480, h = 270;
  let s = (seed * 2654435761 >>> 0) || 7;
  const rnd = () => { s = (s * 1664525 + 1013904223) % 4294967296; return s / 4294967296; };
  const grid = (gw, gh) => { const a = new Float32Array((gw + 1) * (gh + 1)); for (let i = 0; i < a.length; i++) a[i] = rnd() * 2 - 1; return a; };
  // octaves by blob size: 160 / 80 / 40 / 20 / 10 px
  const oct = [[12, .35], [24, .45], [48, .4], [96, .3], [192, .22]].map(([g, a]) => ({ gw: g, gh: Math.ceil(g * h / w), a, v: null }));
  oct.forEach(o => { o.v = grid(o.gw, o.gh); });
  const stain = { gw: 16, gh: 9, v: grid(16, 9) };
  const sm = x => x * x * (3 - 2 * x);
  const val = (o, x, y) => { const fx = x * o.gw, fy = y * o.gh, i = Math.min(o.gw - 1, Math.floor(fx)), j = Math.min(o.gh - 1, Math.floor(fy));
    const u = sm(fx - i), v = sm(fy - j), g = (a, b) => o.v[b * (o.gw + 1) + a];
    return (g(i, j) * (1 - u) + g(i + 1, j) * u) * (1 - v) + (g(i, j + 1) * (1 - u) + g(i + 1, j + 1) * u) * v; };
  const small = new OffscreenCanvas(w, h), sg = small.getContext('2d'), img = sg.createImageData(w, h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const X = (x + .5) / w, Y = (y + .5) / h;
    let n = 0; for (const o of oct) n += o.a * val(o, X, Y);
    const ex = Math.min(X, 1 - X), ey = Math.min(Y, 1 - Y);
    const edge = Math.max(1 - Math.min(ex / 0.16, 1), 0.7 * (1 - Math.min(ey / 0.16, 1)));     // 0 centre .. 1 edge
    const amp = 0.03 + 0.04 * edge;
    const st = Math.max(0, val(stain, X, Y) + .35 * n - .25) * (0.05 + 0.07 * edge);         // darker stain patches
    const band = 0.04 * Math.pow(1 - Math.min(ex / 0.06, 1), 1.5) * (0.5 + 0.9 * Math.max(0, val(oct[1], (X * 3) % 1, Y)));
    const m = 1 + n * amp - st - band - 0.012 * edge;
    const v = Math.max(0, Math.min(255, Math.round(m / 1.1 * 255)));
    const o = (y * w + x) * 4; img.data[o] = img.data[o + 1] = img.data[o + 2] = v; img.data[o + 3] = 255;
  }
  sg.putImageData(img, 0, 0);
  const cv = document.createElement('canvas'); cv.width = W; cv.height = H;
  const g = cv.getContext('2d'); g.imageSmoothingEnabled = true; g.imageSmoothingQuality = 'high';
  g.drawImage(small, 0, 0, W, H);
  // cracks: short, faint, branching hairlines near the L/R edges (no full-height lines), each with a soft fold halo
  const crack = (x, y, ang, len, depth) => {
    const pts = [[x, y]];
    let a = ang, d = 0;
    while (d < len) { const st = 5 + rnd() * 7; a += (rnd() - .5) * 0.7; x += Math.cos(a) * st; y += Math.sin(a) * st; d += st; pts.push([x, y]);
      if (depth < 2 && rnd() < 0.06) crack(x, y, a + (rnd() < .5 ? -1 : 1) * (0.5 + rnd() * .6), len * (0.25 + rnd() * .3), depth + 1); }
    const path = () => { g.beginPath(); pts.forEach(([a1, b1], i) => (i ? g.lineTo(a1, b1) : g.moveTo(a1, b1))); };
    g.save(); g.lineCap = 'round'; g.lineJoin = 'round';
    g.filter = 'blur(2px)'; g.lineWidth = 4; g.strokeStyle = `rgba(120,120,120,${(0.035 + rnd() * .03).toFixed(3)})`; path(); g.stroke();
    g.filter = 'blur(0.6px)'; g.lineWidth = depth ? 0.7 : 0.9; g.strokeStyle = `rgba(90,90,90,${(0.08 + rnd() * .08).toFixed(3)})`; path(); g.stroke();
    g.restore();
  };
  for (let k = 0; k < 7; k++) {
    const left = k % 2 === 0, x = (left ? 0.02 + rnd() * 0.07 : 0.91 + rnd() * 0.07) * W, y = (0.08 + rnd() * 0.84) * H;
    crack(x, y, Math.PI / 2 + (rnd() - .5) * 1.4 + (rnd() < .5 ? Math.PI : 0), 40 + rnd() * 140, 0);
  }
  // foxing specks: denser at the edges
  for (let k = 0; k < 520; k++) {
    const x = rnd() * W, y = rnd() * H, ex = Math.min(x, W - x) / W, ey = Math.min(y, H - y) / H;
    if (rnd() > 0.25 + 0.75 * (1 - Math.min(1, Math.min(ex, ey * 1.4) / 0.18))) continue;
    const r = 2 + rnd() * 3, a = 0.08 + rnd() * 0.25;
    const gr = g.createRadialGradient(x, y, 0, x, y, r); gr.addColorStop(0, `rgba(110,110,110,${a})`); gr.addColorStop(1, 'rgba(110,110,110,0)');
    g.fillStyle = gr; g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fill();
  }
  // a few oval ink dots
  for (let k = 0; k < 9; k++) {
    const x = rnd() * W, y = rnd() * H, rx = 4 + rnd() * 3, ry = rx * (1.2 + rnd() * .4);
    g.fillStyle = `rgba(95,95,95,${(0.25 + rnd() * .2).toFixed(3)})`; g.beginPath(); g.ellipse(x, y, rx, ry, rnd() * Math.PI, 0, Math.PI * 2); g.fill();
  }
  return cv;
}

export class TerraMap {
  constructor(renderer, scene) {
    this.renderer = renderer; this.scene = scene;
    this.world = null; this.stage = null; this.detail = null; this.packs = {};
    this.palette = JSON.parse(JSON.stringify(PALETTE));
    this.look = Object.assign({}, LOOK);
    const U = this.uniforms = {
      tLUT: { value: makeLut() },
      uExag: { value: 0 }, uLodW: { value: 0 }, uLodS: { value: 0 }, uLodD: { value: 0 }, uDetailOn: { value: 0 }, uDrop: { value: 0 }, uDropBox: { value: new THREE.Vector4(0, 0, -1, -1) },
      uStageOn: { value: 0 }, uFillOn: { value: 0 }, uGlowOn: { value: 0 }, uTintOn: { value: 0 }, uDarkOn: { value: 0 },
      uSkin: { value: 0 }, uSkinIn: { value: 0 }, uSkinGrey: { value: 0 }, uWipe: { value: new THREE.Vector4(0, 0, 0, 1) },
      uWipeRing: { value: new THREE.Vector4(1, .55, .15, 6) }, uWipeRingAlpha: { value: 0 },
      uPxScale: { value: 1 }, uViewH: { value: 1080 },
      uL0: { value: new THREE.Vector3() }, uL1: { value: new THREE.Vector3() }, uL2: { value: new THREE.Vector3() },
      uRevOn: { value: 0 }, uHideOn: { value: 0 }, uZoneOn: { value: 0 },
      uZone: { value: new THREE.Vector4() }, uZoneGrade: { value: new THREE.Vector3(.3, .75, .5) },
      uZonePts: { value: Array.from({ length: 24 }, () => new THREE.Vector2()) },
    };
    for (const n of ['A', 'B', 'C', 'D', 'E', 'U']) U['uRev' + n] = { value: Array.from({ length: 4 }, () => new THREE.Vector4()) };
    for (const n of ['Rim', 'Line']) U['uRev' + n] = { value: Array.from({ length: 4 }, () => new THREE.Color(1, 1, 1)) };
    for (const p of ['W', 'S', 'D']) {
      for (const n of ['Terrain', 'Relief', 'Color', 'Ids', 'Aux']) U[`t${p}${n}`] = { value: null };
      U[`u${p}Bounds`] = { value: new THREE.Vector4(0, 0, WORLD, WORLD) };
      U[`u${p}Size`] = { value: new THREE.Vector2(1, 1) };
      U[`u${p}CoastKm`] = { value: 255 };
      U[`u${p}Tex`] = { value: new THREE.Vector2(1, 1) };
    }
    for (const [k, v] of Object.entries(this.look)) if (k.startsWith('u')) U[k] = { value: typeof v === 'string' ? new THREE.Color(...rgb(v)) : v };
    writeRamps(U.tLUT.value, this.palette);
    this.mat = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader: MAP_VERT, fragmentShader: MAP_FRAG, uniforms: U });
    // 2D (uExag = 0): three flat world quads (x wrap copies) sample world + stage packs by position.
    // 3D (uExag > 0): one dense patch over the camera footprint, vertices on a power-of-two world lattice
    // (snapped origin + cell size) so displaced heights never swim while the camera moves.
    // flat world quads reach 1 WORLD past both Mercator edges (+-85.05 deg): the edge rows clamp outwards, so a
    // polar view shows ocean / ice instead of the clear colour
    this.flatW = new THREE.PlaneGeometry(WORLD, 3 * WORLD, 1, 1).translate(WORLD / 2, WORLD / 2, 0);
    this.worldMeshes = [-1, 0, 1].map(k => {
      const m = new THREE.Mesh(this.flatW, this.mat); m.position.x = k * WORLD; m.frustumCulled = false;
      m.renderOrder = -10; scene.add(m); return m;
    });
    this.patchN = 1536;
    this.lightBase = LOOK.uLightAz; this.lightScreen = true;     // maplook §3: light fixed in SCREEN space (upper left)
    this.patch = null;
    this.patchInfo = null;
  }
  setPatchN(n) { this.patchN = n; if (this.patch) { this.patch.geometry.dispose(); this.scene.remove(this.patch); this.patch = null; } }
  ensurePatch() {
    if (this.patch) return this.patch;
    const N = this.patchN, g = new THREE.PlaneGeometry(N, N, N, N).translate(N / 2, N / 2, 0);
    this.patch = new THREE.Mesh(g, this.mat); this.patch.frustumCulled = false; this.patch.renderOrder = -10;
    this.scene.add(this.patch); return this.patch;
  }
  // ground footprint of the camera (z = 0) -> bbox in world units
  footprint(cam) {
    const pts = [], o = cam.position, v = new THREE.Vector3(), maxD = cam.far * 0.4;
    for (const [x, y] of [[-1, -1], [1, -1], [1, 1], [-1, 1], [0, -1], [0, 1]]) {
      v.set(x, y, 0.5).unproject(cam).sub(o).normalize();
      let t = v.z < -1e-6 ? -o.z / v.z : maxD; t = Math.min(t, maxD);
      pts.push([o.x + v.x * t, o.y + v.y * t]);
    }
    pts.push([o.x, o.y]);
    const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  }
  setPalette(p) { Object.assign(this.palette, p || {}); writeRamps(this.uniforms.tLUT.value, this.palette); }
  // base = true (timeline world.look at boot): becomes the look every frame starts from; devices call setLook(o) per
  // frame and resetFrame() restores the base, so frames stay deterministic in any render order
  setLook(o, base = false) {
    for (const [k0, v] of Object.entries(o || {})) {
      if (k0 === 'lightScreen') { this.lightScreen = !!v; continue; }
      if (JS_LOOK.has(k0)) { this.look[k0] = v; continue; }
      if (base && (k0 === 'uLightAz' || k0 === 'lightAz')) this.lightBase = v;
      const k = k0.startsWith('u') ? k0 : 'u' + k0[0].toUpperCase() + k0.slice(1);
      const U = this.uniforms[k]; if (!U) continue;
      if (base) this.look[k] = v;
      if (U.value && U.value.isColor) U.value.setRGB(...rgb(v)); else U.value = v;
    }
  }
  restoreLook() {
    for (const [k, v] of Object.entries(this.look)) {
      const U = this.uniforms[k]; if (!U || k === 'uLightAz' || k === 'uHazeStart' || k === 'uHazeDensity' || k === 'uExag') continue;
      if (U.value && U.value.isColor) U.value.setRGB(...rgb(v)); else U.value = v;
    }
  }
  bindPack(p, prefix) {
    const U = this.uniforms;
    U[`t${prefix}Terrain`].value = p.terrain.texture; U[`t${prefix}Relief`].value = p.relief; U[`t${prefix}Color`].value = p.color;
    U[`t${prefix}Ids`].value = p.ids; U[`t${prefix}Aux`].value = p.aux; this.lutSlots = null;
    U[`u${prefix}Bounds`].value.copy(p.box); U[`u${prefix}Size`].value.copy(p.idSize); U[`u${prefix}CoastKm`].value = p.coastKm; U[`u${prefix}Tex`].value.copy(p.size);
  }
  async loadPack(url) {
    if (!this.packs[url]) this.packs[url] = Pack.load(url, this.renderer);
    return await this.packs[url];
  }
  async setWorld(url) { this.world = await this.loadPack(url); this.bindPack(this.world, 'W'); }
  async setStage(url) {
    if (!url) { this.stage = null; this.uniforms.uStageOn.value = 0; return; }
    const p = await this.loadPack(url);
    if (this.stage === p) return;
    this.stage = p; this.bindPack(p, 'S');
  }
  async setDetail(url) {
    if (!url) { this.detail = null; this.uniforms.uDetailOn.value = 0; return; }
    const p = await this.loadPack(url);
    if (this.detail === p) return;
    this.detail = p; this.bindPack(p, 'D');
  }
  get active() { return [this.world, this.stage, this.detail].filter(Boolean); }
  // per-frame reset (deterministic frames: devices re-apply their state every frame)
  resetFrame() {
    for (const p of this.active) p.fill.clear();
    this.uniforms.uWipe.value.set(0, 0, 0, 1); this.uniforms.uWipeRingAlpha.value = 0; this.uniforms.uSkinGrey.value = 0; this.restoreLook();
    this.revN = 0; this.hideOn = false; this.zoneOn = false; this.glowPx = 0; this.paperAlpha = 0;
  }
  // region effects by key (shot region id / a3 / name, any country a3, or a raw table column); every active pack
  each(key, fn) {
    for (const p of this.active) { const c = p.colOf(key); if (c == null) continue; if (Array.isArray(c)) c.forEach(x => fn(p.fill, x)); else fn(p.fill, c); }
  }
  setFill(key, colour, alpha = 1) { this.each(key, (t, c) => t.set(c, ROW.fill, colour, alpha)); }
  // px: glow radius in screen px for this frame (the shader uses the largest one asked this frame; LOOK uGlowPx default)
  setGlow(key, colour, alpha = 1, px = null) { this.each(key, (t, c) => t.set(c, ROW.glow, colour, alpha)); if (px) this.glowPx = Math.max(this.glowPx || 0, px); }
  setOutline(key, colour, alpha = 1, px = 3) { this.each(key, (t, c) => { t.set(c, ROW.outline, colour, alpha); t.setCh(c, ROW.params, 0, px / 16); }); }
  // hide the borders BETWEEN regions that all have it (KOREA in 1945: no 38th parallel yet); 0..1
  setBorderHide(key, amount = 1) { this.each(key, (t, c) => t.setCh(c, ROW.params, 1, amount)); if (amount > 0) this.hideOn = true; }
  // flat fill: the fill colour without relief (fills before an extrusion); 0..1
  setFlat(key, amount = 1) { this.each(key, (t, c) => t.setCh(c, ROW.params, 2, amount)); }
  // REVEAL field on a region's fill (max 4 per frame). cfg: {mode:'radial'|'tiles', seeds:[[X,Y],..] (world units, <= 2),
  //  radius (world units, radial), rim_px 12, rim:'#ffffff', rim_amt .65, under:[colour, alpha] (shown where not covered),
  //  cell (world units), rot (deg), speed (world units/s), jitter (s), tau (s since start), front (s white), bare (0..1),
  //  gap_px 2, grid_alpha 0, grid_px 1, line:'#6b5a2a'}
  setReveal(key, cfg) {
    const k = this.revN || 0; if (k >= 4) return -1;
    this.revN = k + 1;
    const U = this.uniforms, sd = cfg.seeds || [[0, 0]], s0 = sd[0], s1 = sd[1] || sd[0];
    const tiles = cfg.mode === 'tiles';
    U.uRevA.value[k].set(s0[0], s0[1], s1[0], s1[1]);
    U.uRevB.value[k].set(cfg.radius || 0, tiles ? (cfg.gap_px ?? 2) : (cfg.rim_px ?? 12), tiles ? 2 : 1, sd.length);
    U.uRevC.value[k].set(cfg.cell || 1, (cfg.rot || 0) * Math.PI / 180, cfg.speed || 1, cfg.jitter || 0);
    U.uRevD.value[k].set(cfg.tau || 0, cfg.front ?? 0.2, cfg.rim_amt ?? 0.65, cfg.bare || 0);
    U.uRevE.value[k].set(cfg.grid_alpha || 0, cfg.grid_px ?? 1, 0, 0);
    const un = cfg.under || [null, 0], uc = rgb(un[0] || '#000000');
    U.uRevU.value[k].set(uc[0], uc[1], uc[2], un[1] || 0);
    U.uRevRim.value[k].setRGB(...rgb(cfg.rim || '#ffffff')); U.uRevLine.value[k].setRGB(...rgb(cfg.line || '#6b5a2a'));
    this.each(key, (t, c) => t.setByte(c, ROW.ext, 0, k + 1));
    return k;
  }
  // ZONE (#135): pts [[X,Y],..] world units (<= 24, extend past the frame), side +1 = left of the direction of travel;
  // feather px, amount 0..1, sat x, lum x, water = share of the effect on sea/lakes (ref 181.6: an inland zone)
  setZone(pts, { side = 1, feather = 38, amount = 1, sat = 0.3, lum = 0.75, water = 0.5 } = {}) {
    const U = this.uniforms, n = Math.min(24, pts.length);
    for (let i = 0; i < 24; i++) { const q = pts[Math.min(i, n - 1)]; U.uZonePts.value[i].set(q[0], q[1]); }
    U.uZone.value.set(n, side, feather, amount); U.uZoneGrade.value.set(sat, lum, water); this.zoneOn = amount > 0;
  }
  // first matching shape {polys, members?} of a region / group key in the active packs (detail, stage, world)
  async shapeOf(key, packs = null) {
    const K = String(key).toUpperCase();
    for (const p of (packs || [this.detail, this.stage, this.world]).filter(Boolean)) {
      const sh = await p.shapes(), man = p.m;
      // a pack where the region is off stage has its entry with EMPTY outlines - look on (10-12: NOR extrusion died
      // with "Value is outside the 'unsigned long' value range" on an empty shape's inverted box)
      const ok = x => x && x.polys && x.polys.length;
      for (const g of (sh.groups || [])) if (String(g.id).toUpperCase() === K && ok(g)) return g;
      const r = (man.regions || []).find(r => [r.id, r.a3, r.name].some(v => v != null && String(v).toUpperCase() === K));
      if (r) { const s2 = (sh.regions || []).find(x => x.index === r.index); if (ok(s2)) return s2; }
      const g2 = (man.groups || []).find(g => String(g.name || '').toUpperCase() === K);
      if (g2) { const s3 = (sh.groups || []).find(x => x.id === g2.id); if (ok(s3)) return s3; }
    }
    return null;
  }
  // PARCHMENT overlay (STYLE_BIBLE 5d): static screen-locked multiply over the whole scene (map + sprites), under the
  // 2D overlay canvas (HUD, book, pills stay clean). alpha 0..1 (ramp it over 2 frames); seed fixes the sheet.
  setPaper(alpha, seed = 7) {
    if (alpha <= 0 && !this.paper) return;
    if (!this.paper || this.paper.seed !== seed) this.makePaper(seed);
    this.paperAlpha = clamp(alpha);
  }
  makePaper(seed) {
    if (this.paper) { this.scene.remove(this.paper.mesh); this.paper.tex.dispose(); }
    const tex = new THREE.CanvasTexture(paperCanvas(seed)); tex.colorSpace = NOCS; tex.flipY = true;
    const mat = new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3, transparent: true, depthTest: false, depthWrite: false,
      blending: THREE.CustomBlending, blendEquation: THREE.AddEquation, blendSrc: THREE.DstColorFactor, blendDst: THREE.ZeroFactor,
      uniforms: { tPaper: { value: tex }, uPaperA: { value: 0 } },
      vertexShader: 'out vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy * 2., 0., 1.); }',
      fragmentShader: `precision highp float; uniform sampler2D tPaper; uniform float uPaperA; in vec2 vUv; out vec4 o;
        void main(){ float m = texture(tPaper, vUv).r * 1.1; vec3 k = 1. - (1. - m) * vec3(1., 1.05, 1.12);
          o = vec4(mix(vec3(1.), k, uPaperA), 1.); }`,
    });
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), mat);
    mesh.frustumCulled = false; mesh.renderOrder = 1e6; mesh.visible = false; this.scene.add(mesh);
    this.paper = { seed, tex, mat, mesh };
  }
  setTint(key, colour, alpha = 0.7) { this.each(key, (t, c) => t.set(c, ROW.tint, colour, alpha)); }
  // darken: saturation x sat, luminance x lum (maplook 2c: Bolivia 0.25 / 0.81); focus: exempt from global land desaturation
  setDarken(key, sat = 0.25, lum = 0.81, amount = 1) { this.each(key, (t, c) => t.setRaw(c, ROW.dark, [(1 - sat) * amount, (1 - lum) * amount, 0, 1])); }
  setFocus(key, amount = 1) {
    this.each(key, (t, c) => { const o = (ROW.dark * t.W + c) * 4; t.data[o + 2] = clamp(amount) * 255; t.data[o + 3] = 255; t.dirty = true; t.used[ROW.dark] = true; });
  }
  setSkinGrey(v) { this.uniforms.uSkinGrey.value = Math.max(0, Math.min(1, v)); }
  setSkin(v, inside = null) { this.uniforms.uSkin.value = v; this.uniforms.uSkinIn.value = inside == null ? v : inside; }
  // radial wipe in logical screen px (1920x1080, y down): inside the circle shows skinIn
  setWipe(cx, cy, r, soft = 2, ring = null, ringPx = 6, ringAlpha = 1) {
    this.uniforms.uWipe.value.set(cx, cy, r, soft);
    if (ring) { const [a, b, c] = rgb(ring); this.uniforms.uWipeRing.value.set(a, b, c, ringPx); this.uniforms.uWipeRingAlpha.value = ringAlpha; }
  }
  // e = the timeline's exaggeration; the uniform (and heightAt) get e x the zoom-aware gain of this frame's span
  // (core sets map.viewSpanKm = camera span_km before calling setExag)
  setExag(e) { this.exagRaw = Math.max(0, e); this.uniforms.uExag.value = this.exagRaw * (this.exagRaw > 0 ? this.exagGain() : 1); }
  exagGain(span = this.viewSpanKm) {
    const L = this.look; if (!span || !(L.exagRefKm > 0)) return 1;
    const g = clamp(Math.pow(span / L.exagRefKm, L.exagSpanK ?? 0.8), 1, L.exagGainMax ?? 2.5), f = L.exagFadeKm || [1e9, 2e9];
    const x = clamp((span - f[0]) / Math.max(1, f[1] - f[0])), w = 1 - x * x * (3 - 2 * x);
    return 1 + (g - 1) * w;
  }
  // terrain height (world units) under lon/lat at the current exaggeration
  heightAt(lon, lat) {
    const e = this.uniforms.uExag.value; if (e <= 0) return 0;
    const p = ll2w(lon, lat);
    let m = this.detail ? this.detail.elevAtW(p.x, p.y) : null;
    if (m == null && this.stage) m = this.stage.elevAtW(p.x, p.y);
    if (m == null && this.world) m = this.world.elevAtW(((p.x % WORLD) + WORLD) % WORLD, p.y);
    return (m || 0) * e * WORLD / 40075016.686 / Math.cos(Math.max(-85, Math.min(85, lat)) * Math.PI / 180);
  }
  // per frame before rendering: mesh choice, uniforms that depend on the view
  update(cam, pxScale, viewH, bearing = 0, camDist = 1) {
    const U = this.uniforms, dense = U.uExag.value > 0;
    // aerial haze scales with the camera distance: starts at hazeStartK*d, ~63 % at (hazeStartK + hazeRangeK)*d
    U.uHazeStart.value = this.look.hazeStartK * camDist; U.uHazeDensity.value = 1 / (this.look.hazeRangeK * camDist);
    U.uLightAz.value = this.lightBase + (this.lightScreen ? bearing : 0);
    const alt = U.uSunAlt.value * Math.PI / 180;
    [U.uL0, U.uL1, U.uL2].forEach((L, i) => { const az = (U.uLightAz.value + [0, -45, 45][i]) * Math.PI / 180;
      L.value.set(Math.sin(az) * Math.cos(alt), Math.cos(az) * Math.cos(alt), Math.sin(alt)); });
    const k0 = Math.floor(cam.position.x / WORLD);
    this.worldMeshes.forEach((m, i) => { m.position.x = (k0 + i - 1) * WORLD; m.visible = !dense; });
    if (dense) {
      const P = this.ensurePatch(), N = this.patchN;
      const [x0, y0, x1, y1] = this.footprint(cam);
      const mx = (x1 - x0) * 0.12, my = (y1 - y0) * 0.12;
      const size = Math.max(x1 - x0 + 2 * mx, y1 - y0 + 2 * my);
      const c = Math.pow(2, Math.ceil(Math.log2(size / N)));
      const ox = Math.floor(((x0 + x1) / 2 - N * c / 2) / c) * c, oy = Math.floor(((y0 + y1) / 2 - N * c / 2) / c) * c;
      P.position.set(ox, oy, 0); P.scale.set(c, c, 1); P.visible = true; P.updateMatrixWorld(true);
      const tw = this.world ? (this.world.box.z - this.world.box.x) / this.world.size.x : 1;
      U.uLodW.value = Math.max(0, Math.log2(c / tw));
      if (this.stage) { const ts = (this.stage.box.z - this.stage.box.x) / this.stage.size.x; U.uLodS.value = Math.max(0, Math.log2(c / ts)); }
      if (this.detail) { const td = (this.detail.box.z - this.detail.box.x) / this.detail.size.x; U.uLodD.value = Math.max(0, Math.log2(c / td)); }
      this.patchInfo = { c, ox, oy, N };
    } else if (this.patch) this.patch.visible = false;
    U.uStageOn.value = this.stage ? (this.stagePresence ?? 1) : 0;
    U.uDetailOn.value = this.detail ? (this.detailPresence ?? 1) : 0;
    const on = {}, lut = this.uniforms.tLUT.value, slots = [this.world, this.stage, this.detail];
    const key = slots.map(p => (p ? p.base : '-')).join('|');
    slots.forEach((p, i) => {
      if (!p) return;
      for (const r of Object.keys(p.fill.used)) on[r] = 1;
      if (p.fill.dirty || this.lutSlots !== key) { lut.image.data.set(p.fill.data, i * 8 * 1024 * 4); p.fill.dirty = false; lut.needsUpdate = true; }
    });
    this.lutSlots = key;
    U.uFillOn.value = (on[ROW.fill] || on[ROW.outline]) ? 1 : 0; U.uGlowOn.value = on[ROW.glow] ? 1 : 0;
    U.uTintOn.value = on[ROW.tint] ? 1 : 0; U.uDarkOn.value = on[ROW.dark] ? 1 : 0;
    U.uRevOn.value = this.revN > 0 ? 1 : 0; U.uHideOn.value = this.hideOn ? 1 : 0; U.uZoneOn.value = this.zoneOn ? 1 : 0;
    U.uGlowPx.value = this.glowPx || this.look.uGlowPx;
    if (this.paper) { this.paper.mat.uniforms.uPaperA.value = this.paperAlpha || 0; this.paper.mesh.visible = (this.paperAlpha || 0) > 0; }
    U.uPxScale.value = pxScale; U.uViewH.value = viewH;
  }
}
