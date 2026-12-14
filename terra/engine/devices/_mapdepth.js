// mapdepth shared helpers (not a device: the leading underscore keeps it out of beat names).
// - mapLayer(ctx, order): a screen-space 2D canvas drawn INTO the WebGL scene as a clip-space quad at renderOrder `order`
//   (map = -10, stickers/sprites >= 100), so map-anchored vector art (lines, rifts, extrusions, arcs) sits UNDER the
//   stickers and gets the post grade (vignette) like the map. Draw in logical 1920x1080 px. Cleared once per frame.
// - shapes / paths: region outlines from the stage pack's regions.json (data.py), path specs -> world polylines.
// - colours by role and skin (STYLE_BIBLE 4a).
const LAYERS = new WeakMap();

export function mapLayer(ctx, order = 40) {
  const { THREE, scene } = ctx;
  let all = LAYERS.get(scene);
  if (!all) { all = {}; LAYERS.set(scene, all); }
  if (all[order]) return all[order];
  const vw = Math.round(ctx.W * ctx.pxScale), vh = Math.round(ctx.H * ctx.pxScale);
  const cv = document.createElement('canvas'); cv.width = vw; cv.height = vh;
  const g = cv.getContext('2d');
  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.NoColorSpace; tex.premultiplyAlpha = true; tex.minFilter = THREE.LinearFilter; tex.generateMipmaps = false;
  const mat = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3, transparent: true, depthTest: false, depthWrite: false,
    blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor,
    blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneMinusSrcAlphaFactor,
    uniforms: { tL: { value: tex } },
    vertexShader: 'out vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy * 2., 0., 1.); }',
    fragmentShader: 'precision highp float; uniform sampler2D tL; in vec2 vUv; out vec4 o; void main(){ o = texture(tL, vUv); }',
  });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), mat);
  mesh.frustumCulled = false; mesh.renderOrder = order; mesh.visible = false;
  scene.add(mesh);
  const L = {
    g, cv, tex, mesh, phase: 'update', drawn: false,
    // call from every device's pre(t): the first pre of a frame clears the canvas
    begin() {
      if (L.phase === 'pre') return;
      L.phase = 'pre'; L.q = [];
      if (L.drawn) { g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, vw, vh); }
      L.drawn = false; mesh.visible = false;
    },
    // call from update() before drawing: returns the 2D context in logical px
    use() {
      L.phase = 'update';
      if (!L.drawn) { L.drawn = true; mesh.visible = true; tex.needsUpdate = true; }
      g.setTransform(ctx.pxScale, 0, 0, ctx.pxScale, 0, 0);
      tex.needsUpdate = true;
      return g;
    },
    end() { L.phase = 'update'; },
    // painter's order for 2.5D blocks: queue(key, fn) in update(), flush() in late() (core calls late() after every
    // update); the first flush of a frame draws all queued closures sorted by key (screen y of the footprint bottom:
    // nearer = lower on screen = drawn later)
    q: [],
    queue(key, fn) { L.q.push([key, L.q.length, fn]); },
    flush() {
      if (!L.q.length) return;
      const q = L.q.sort((a, b) => a[0] - b[0] || a[1] - b[1]); L.q = [];
      const g2 = L.use(); for (const [, , fn] of q) { g2.save(); fn(g2); g2.restore(); }
    },
  };
  all[order] = L;
  return L;
}

// ---- projection ----
export function wToScreen(ctx, X, Y, hM = 0) {
  const v = new ctx.THREE.Vector3(X, Y, 0);
  if (ctx.map.getExag() > 0) { const ll = ctx.w2ll(X, Y); v.z = ctx.map.heightAt(ll.lon, ll.lat) + hM * ctx.util.unitsPerMetre(ll.lat); }
  return ctx.toScreen(v);
}
// project a world ring/polyline, dropping points closer than minPx to the previous one
export function projectLine(ctx, pts, minPx = 0.8) {
  const out = [];
  let lx = 1e9, ly = 1e9;
  for (let i = 0; i < pts.length; i++) {
    const s = wToScreen(ctx, pts[i][0], pts[i][1]);
    if (i === pts.length - 1 || Math.abs(s.x - lx) + Math.abs(s.y - ly) >= minPx) { out.push([s.x, s.y]); lx = s.x; ly = s.y; }
  }
  return out;
}
export function llAt(ctx, a) {
  if (!a) return null;
  if (Array.isArray(a)) return { lon: a[0], lat: a[1] };
  if (a.lon != null) return { lon: a.lon, lat: a.lat };
  return null;
}
// world units per logical screen px at time t (2D map camera)
export function unitsPerPx(ctx, t) {
  const s = ctx.rig.state(t);
  return s.span_km * ctx.util.unitsPerKm(s.lat) / ctx.W;
}

// ---- shapes ----
const SHAPES = new Map();
export async function regionShape(ctx, key, beat = {}) {
  if (!key) return null;
  if (typeof key === 'object' && !Array.isArray(key)) key = key.a3 ?? key.key ?? key.id ?? key.name;
  const ck = `${key}|${beat.shapes || ''}`;
  if (SHAPES.has(ck)) return SHAPES.get(ck);
  const p = (async () => {
    const map = ctx.map.raw;
    if (beat.shapes) {                               // explicit pack folder
      const P = await map.loadPack(ctx.resolve(beat.shapes));
      return await map.shapeOf(key, [P]);
    }
    // packs of the shot active at the beat, then every stage / detail pack in the timeline
    const tl = ctx.timeline, urls = [];
    // shots + camera beats / track entries that switch packs (sample: no legacy shots, packs on camera beats)
    const hasPk = s => s && (s.stage !== undefined || s.detail !== undefined);
    const shots = (tl.shots || []).concat((tl.beats || []).filter(hasPk), ((tl.tracks || {}).camera || []).filter(hasPk)).sort((a, b) => a.t - b.t);
    let st = (tl.world || {}).stage, dt = (tl.world || {}).detail;
    urls.push(st, dt);                               // the world's packs = active before the first switch
    for (const s of shots) { if (s.stage !== undefined) st = s.stage; if (s.detail !== undefined) dt = s.detail; if (s.t <= (beat.t ?? 0)) { urls.unshift(st, dt); } else urls.push(st, dt); }   // stage first: a detail pack clips big regions
    for (const s of shots) urls.push(s.stage, s.detail);
    const seen = new Set();
    for (const u of urls) {
      if (!u || seen.has(u)) continue; seen.add(u);
      try { const P = await map.loadPack(ctx.resolve(u)); const r = await map.shapeOf(key, [P]); if (r) return r; } catch (e) { /* next */ }
    }
    return null;
  })();
  SHAPES.set(ck, p);
  return p;
}
// largest outer ring of a shape (world units)
export function mainRing(shape) {
  let best = null, ba = -1;
  for (const poly of (shape && shape.polys) || []) { const a = Math.abs(ringArea(poly[0])); if (a > ba) { ba = a; best = poly[0]; } }
  return best;
}
export function ringArea(r) { let a = 0; for (let i = 0, n = r.length; i < n; i++) { const p = r[i], q = r[(i + 1) % n]; a += p[0] * q[1] - q[0] * p[1]; } return a / 2; }
export function shapeBox(shape) {
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  for (const poly of shape.polys) for (const [x, y] of poly[0]) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
  return [x0, y0, x1, y1];
}
export function shapeCentroid(shape) {
  let A = 0, cx = 0, cy = 0;
  for (const poly of shape.polys) { const r = poly[0]; for (let i = 0, n = r.length; i < n; i++) { const p = r[i], q = r[(i + 1) % n], c = p[0] * q[1] - q[0] * p[1]; A += c; cx += (p[0] + q[0]) * c; cy += (p[1] + q[1]) * c; } }
  return A ? [cx / (3 * A), cy / (3 * A)] : null;
}

// ---- paths: 'parallel:38' | {parallel:38, from:124, to:131} | [[lon,lat],...] | {border:['KOR','PRK']} | {outline:'KOR'}
export async function resolvePath(ctx, spec, beat = {}) {
  const ll2w = (lon, lat) => { const p = ctx.ll2w(lon, lat); return [p.x, p.y]; };
  if (typeof spec === 'string' && spec.startsWith('parallel:')) spec = { parallel: +spec.slice(9) };
  if (typeof spec === 'string' && spec.startsWith('border:')) spec = { border: spec.slice(7).split(/[\/,+]/) };
  if (typeof spec === 'string' && spec.startsWith('outline:')) spec = { outline: spec.slice(8) };
  if (Array.isArray(spec)) return spec.map(q => (Array.isArray(q) ? ll2w(q[0], q[1]) : ll2w(q.lon, q.lat)));
  if (spec && spec.parallel != null) {
    let a = spec.from ?? beat.from_lon, b = spec.to ?? beat.to_lon;
    if (a == null || b == null) { const s = ctx.rig.state(beat.t ?? 0); const half = s.span_km / 111.32 / Math.cos(s.lat * Math.PI / 180) * 0.75; a = a ?? s.lon - half; b = b ?? s.lon + half; }
    const n = 16, out = [];
    for (let i = 0; i <= n; i++) out.push(ll2w(a + (b - a) * i / n, spec.parallel));
    return out;
  }
  if (spec && spec.outline) { const sh = await regionShape(ctx, spec.outline, beat); return sh ? mainRing(sh).concat([mainRing(sh)[0]]) : []; }
  if (spec && spec.border) {
    const [A, B] = await Promise.all(spec.border.map(k => regionShape(ctx, k, beat)));
    if (!A || !B) return [];
    const ra = mainRing(A), pts = B.polys.flatMap(p => p[0]);
    let tol = 0; for (let i = 1; i < Math.min(ra.length, 200); i++) tol = Math.max(tol, Math.hypot(ra[i][0] - ra[i - 1][0], ra[i][1] - ra[i - 1][1]));
    tol = Math.max(tol * 0.6, 1e-3);
    const near = ra.map(p => pts.some(q => Math.abs(q[0] - p[0]) < tol && Math.abs(q[1] - p[1]) < tol));
    let best = [0, 0], i = 0; const n = ra.length;           // longest cyclic run of shared vertices
    while (i < 2 * n) { if (near[i % n]) { let j = i; while (j < i + n && near[j % n]) j++; if (j - i > best[1] - best[0]) best = [i, j]; i = j; } else i++; }
    const run = []; for (let k = best[0]; k < best[1]; k++) run.push(ra[k % n]);
    if (run.length > 1 && run[0][0] > run[run.length - 1][0]) run.reverse();   // W -> E
    return run;
  }
  return [];
}
// polyline (screen px) -> {pts, cum (cumulative length), len}
export function measure(pts) {
  const cum = [0];
  for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  return { pts, cum, len: cum[cum.length - 1] || 0 };
}
// point + tangent at arc length s
export function at(m, s) {
  const { pts, cum } = m; s = Math.max(0, Math.min(m.len, s));
  let i = 1; while (i < cum.length - 1 && cum[i] < s) i++;
  const a = pts[i - 1], b = pts[i] || a, L = Math.max(1e-6, cum[i] - cum[i - 1]), u = (s - cum[i - 1]) / L;
  return { x: a[0] + (b[0] - a[0]) * u, y: a[1] + (b[1] - a[1]) * u, tx: (b[0] - a[0]) / L, ty: (b[1] - a[1]) / L, i };
}
// sub-polyline from arc length s0 to s1
export function slice(m, s0, s1) {
  const out = [], A = at(m, s0), B = at(m, s1);
  out.push([A.x, A.y]);
  for (let i = A.i; i < B.i; i++) out.push(m.pts[i]);
  out.push([B.x, B.y]);
  return out;
}
export function strokePts(g, pts) { g.beginPath(); pts.forEach((p, i) => (i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]))); }
// resample a world polyline every `step` world units (keeps the ends)
export function resample(pts, step) {
  const out = [pts[0]];
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 1], b = pts[i], L = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.max(1, Math.ceil(L / step));
    for (let k = 1; k <= n; k++) out.push([a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n]);
  }
  return out;
}

// ---- colours ----
const ROLES = {          // [colour skin, sepia skin] - STYLE_BIBLE 4a
  a: ['#f0c91b', '#e8c129'], winner: ['#f0c91b', '#e8c129'], yellow: ['#f0c91b', '#e8c129'],
  b: ['#f02709', '#d97858'], loser: ['#f02709', '#d97858'], red: ['#f02709', '#d97858'],
  gold: ['#fdd25e', '#dda02a'], empire: ['#c07a35', '#efbc41'], disputed: ['#f4b921', '#f5b81e'], mint: ['#2eb870', '#2eb870'],
  salmon: ['#ff764a', '#f06a50'], olive: ['#907d56', '#907d56'], ruined: ['#786b55', '#786b55'], coffee: ['#b79468', '#b79468'],
  farmland: ['#85cd59', '#85cd59'], paddy: ['#86b84a', '#86b84a'], copper: ['#e87a3a', '#e87a3a'], oil: ['#8d8574', '#8d8574'],
};
const WALLS = { '#f0c91b': '#e0b400', '#e8c129': '#d4a816', '#f02709': '#8b1a0a', '#d97858': '#b4553a', '#2eb870': '#0d4e2b' };
export function roleColour(beat, skin = 0, key = 'color') {
  if (beat[key] && String(beat[key])[0] === '#') return beat[key];
  const r = String(beat[key] || beat.role || 'a').toLowerCase(), e = ROLES[r];
  if (!e) return beat[key] || '#f0c91b';
  return (beat.skin === 'sepia' || (beat.skin == null && skin > 0.5)) ? e[1] : e[0];
}
export function wallColour(top) { return WALLS[String(top).toLowerCase()] || null; }
export function hex2rgb(h) { const n = parseInt(String(h).slice(1, 7), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
export function mixHex(a, b, p) { const A = hex2rgb(a), B = hex2rgb(b); return '#' + A.map((v, i) => Math.round(v + (B[i] - v) * p).toString(16).padStart(2, '0')).join(''); }
export function shadeHex(a, k) { const A = hex2rgb(a); return '#' + A.map(v => Math.max(0, Math.min(255, Math.round(v * k))).toString(16).padStart(2, '0')).join(''); }
export const rgba = (h, a) => { const [r, g, b] = hex2rgb(h); return `rgba(${r},${g},${b},${(+a).toFixed(4)})`; };
export function keysOf(target) {
  const arr = Array.isArray(target) ? target : [target];
  return arr.map(k => (k && typeof k === 'object') ? (k.a3 ?? k.key ?? k.id ?? k.name) : k).filter(k => k != null);
}
// fade in / out envelope with an optional `until` (+out s)
export function life(t, beat, inDur = 0, out = 0.3) {
  if (t < beat.t) return 0;
  let a = inDur > 0 ? Math.min(1, (t - beat.t) / inDur) : 1;
  if (beat.until != null) a *= 1 - Math.max(0, Math.min(1, (t - beat.until) / Math.max(1e-6, beat.out ?? out)));
  return Math.max(0, a);
}
// sticker image (icons/index.json slug or a path) -> HTMLImageElement; uses the no-shadow '_outline' variant
const ICONS = 'Desktop/Frontier/terra/assets/icons/';
export async function iconImage(ctx, icon) {
  if (!icon) return null;
  const p = /[\/.]/.test(icon) ? icon : `~/${ICONS}${icon}_outline.png`;
  try { return await ctx.assets.image(p); } catch (e) { console.warn(`mapdepth icon ${icon}: ${e}`); return null; }
}
// draw a sticker with its separate soft shadow (offset grows with lift); (x, y) = anchor in px, anchor = [ax, ay] in 0..1
export function drawSticker(g, img, x, y, size, { anchor = [0.5, 0.5], rot = 0, alpha = 1, lift = 0, sx = 1, sy = 1, shadow = 0.45 } = {}) {
  if (!img || alpha <= 0) return;
  const s = size / Math.max(img.width, img.height), w = img.width * s, h = img.height * s;
  const draw = (dx, dy, filt, a) => {
    g.save(); g.globalAlpha = a; if (filt) g.filter = filt;
    g.translate(x + dx, y + dy); g.rotate(rot); g.scale(sx, sy);
    g.drawImage(img, -anchor[0] * w, -anchor[1] * h, w, h); g.restore();
  };
  if (shadow > 0) draw(3 + lift * 0.6, 5 + lift, `brightness(0) blur(${(7 + lift * 0.3).toFixed(1)}px)`, alpha * shadow * Math.max(0.35, 1 - lift / 120));
  draw(0, 0, null, alpha);
}

// ---- 2.5D blocks (#39/#40): OBLIQUE screen-space shear = stacked copies of the footprint shifted straight UP on screen
// (walls hang straight down whatever the map roll), one copy per `band` px graded wall -> base, banding +-4 %.
// polys: [[outerRing, hole, ...], ...] in screen px. D > 0 = block of D px; D < 0 = pit (sink below the map).
export function polysPath(polys, dy = 0) {
  const P = new Path2D();
  for (const poly of polys) for (const r of poly) { r.forEach((p, i) => (i ? P.lineTo(p[0], p[1] + dy) : P.moveTo(p[0], p[1] + dy))); P.closePath(); }
  return P;
}
export function drawBlock(g, polys, D, { top, wallTop = null, wallBase = null, rim = '#ffffff', rimPx = 2.5, band = 2, alpha = 1,
  inner = null, innerPx = 1.3, topAlpha = 1, banding = 0, rimAlpha = 1 } = {}) {
  if (alpha <= 0) return;
  const P = polysPath(polys);
  const wt = wallTop || shadeHex(top, 0.92), wb = wallBase || shadeHex(wt, 0.42);
  g.save(); g.globalAlpha = alpha;
  if (D >= 0) {
    const n = Math.max(0, Math.floor(D / band));
    for (let k = 0; k <= n; k++) {
      const y = Math.min(D, k * band), u = D > 0 ? y / D : 1;
      const c = mixHex(wb, wt, Math.pow(u, 0.8));             // smooth top -> base gradient (fix-mapdepth: no 2 px banding)
      g.save(); g.translate(0, -y);
      g.fillStyle = banding > 0 ? shadeHex(c, 1 + banding * Math.sin(y * 0.9)) : c; g.fill(P, 'evenodd'); g.restore();
    }
    g.save(); g.translate(0, -D);
    g.globalAlpha = alpha * topAlpha; g.fillStyle = top; g.fill(P, 'evenodd');
    if (inner) { g.strokeStyle = 'rgba(255,255,255,0.8)'; g.lineWidth = innerPx; g.lineJoin = 'round'; g.stroke(polysPath(inner)); }
    if (rimPx > 0 && rimAlpha > 0) { g.globalAlpha = alpha * rimAlpha; g.strokeStyle = rim; g.lineWidth = rimPx; g.lineJoin = 'round'; g.stroke(P); }
    g.restore();
  } else {                                     // pit: walls on the upper edges, floor shifted down, rim at map level
    const d = -D, n = Math.max(0, Math.floor(d / band));
    g.save(); g.clip(P, 'evenodd');
    const pw0 = wallTop || '#3e0a05', pw1 = wallBase || '#5a120a';
    for (let k = 0; k <= n; k++) {
      const y = Math.min(d, k * band);
      g.save(); g.translate(0, y); g.fillStyle = mixHex(pw0, pw1, d > 0 ? y / d : 1); g.fill(P, 'evenodd'); g.restore();
    }
    g.save(); g.translate(0, d); g.fillStyle = shadeHex(top, 0.85); g.fill(P, 'evenodd'); g.restore();
    g.restore();
    if (rimPx > 0) { g.strokeStyle = rim; g.lineWidth = rimPx * 0.8; g.lineJoin = 'round'; g.stroke(P); }
  }
  g.restore();
}
// SINK-TO-FRACTION GHOST (ref HALF 360.0): the old TOP FACE stays as a translucent cream sheet at the old height D0 over
// everything under it (the sunk block's top reads lighter where the sheet covers it, the map / walls behind go pale),
// with a white dashed outline (2 px, 10/8) and dashed vertical edges at the silhouette's left/right extremes down to
// the current top D1 - the 'volume' the block fell out of. alpha = sheet opacity (ref ~.22-.26 white over the red).
export function drawGhost(g, polys, D1, D0, { color = '#fff3d6', alpha = 0.25, dash = [10, 8], line = '#ffffff', linePx = 2, lineAlpha = 0.95, pxScale = 1 } = {}) {
  if (D0 <= D1 + 0.5 || alpha <= 0) return;
  const P = polysPath(polys), k = Math.min(1, alpha / 0.25);
  g.save(); g.translate(0, -D0); g.globalAlpha = alpha; g.fillStyle = color; g.fill(P, 'evenodd'); g.restore();
  // silhouette extremes of the outer rings -> vertical dashed edges between the two heights
  let L = null, R = null;
  for (const poly of polys) for (const p of poly[0]) { if (!L || p[0] < L[0]) L = p; if (!R || p[0] > R[0]) R = p; }
  g.save(); g.setLineDash(dash); g.strokeStyle = line; g.lineWidth = linePx; g.lineJoin = 'round'; g.lineCap = 'round';
  g.globalAlpha = lineAlpha * k;
  g.save(); g.translate(0, -D0); g.stroke(P); g.restore();
  g.beginPath(); for (const q of [L, R]) if (q) { g.moveTo(q[0], q[1] - D0); g.lineTo(q[0], q[1] - D1); } g.stroke();
  g.restore();
}
// ---- BLOCK OUTLINE (fix-mapdepth, review 'comb walls / stalactite base / island scribbles'): the extruded footprint is a
// SMOOTHED version of the region at the scale it is seen: rasterised at ~1 px per screen px (camera at tScale), CLOSED
// (blur + threshold low, blur + threshold high: bays narrower than ~2 close_px fill in, coastal islets merge into the
// mainland), lightly smoothed, traced (marching squares) and simplified (Douglas-Peucker simplify_px); blobs smaller than
// min_island_pct % of the total area are dropped (they stay as flat map fill, like Alaska beside the ref x8 block).
// Returns world polys [[ring]] (holes as their own rings; drawn with the even-odd rule). Cached per shape + scale.
const BLOCKS = new Map();
export function blockPolys(ctx, shape, tScale, { close_px = 5, smooth_px = 1.5, simplify_px = 0.8, min_island_pct = 1.5, min_island_px = 0 } = {}) {
  let upx = unitsPerPx(ctx, tScale);
  let [x0, y0, x1, y1] = shapeBox(shape);
  // cap the raster (10-12): a whole country or state seen from a close camera asked for a ~20k px canvas and the
  // device died with "RangeError: Out of memory at ImageData creation"; past the cap the outline is traced coarser
  // (most of such a region is off screen anyway)
  { const w0 = (x1 - x0) / upx, h0 = (y1 - y0) / upx;
    upx *= Math.max(1, Math.sqrt((w0 * h0) / 9e6), w0 / 6000, h0 / 6000); }
  const key = `${shape.id ?? shape.index ?? ''}|${shape.polys.length}|${upx.toPrecision(4)}|${close_px}|${smooth_px}|${simplify_px}|${min_island_pct}|${min_island_px}`;
  if (BLOCKS.has(key)) return BLOCKS.get(key);
  const pad = Math.ceil(close_px * 4 + 6), W = Math.ceil((x1 - x0) / upx) + 2 * pad, H = Math.ceil((y1 - y0) / upx) + 2 * pad;
  const cv = new OffscreenCanvas(W, H), g = cv.getContext('2d', { willReadFrequently: true });
  const toPx = (p) => [(p[0] - x0) / upx + pad, (y1 - p[1]) / upx + pad];   // world y up -> raster y down
  const fieldOf = () => { const d = g.getImageData(0, 0, W, H).data, f = new Float32Array(W * H); for (let i = 0; i < W * H; i++) f[i] = d[i * 4] / 255; return f; };
  const putField = (f, thr) => { const im = g.createImageData(W, H); for (let i = 0; i < W * H; i++) { const v = f[i] >= thr ? 255 : 0; im.data[i * 4] = im.data[i * 4 + 1] = im.data[i * 4 + 2] = v; im.data[i * 4 + 3] = 255; } g.putImageData(im, 0, 0); };
  const blurPass = (px) => { const tmp = new OffscreenCanvas(W, H), tg = tmp.getContext('2d'); tg.drawImage(cv, 0, 0); g.save(); g.fillStyle = '#000'; g.fillRect(0, 0, W, H); g.filter = `blur(${px}px)`; g.drawImage(tmp, 0, 0); g.restore(); };
  g.fillStyle = '#000'; g.fillRect(0, 0, W, H); g.fillStyle = '#fff';
  const P = new Path2D();
  for (const poly of shape.polys) for (const r of poly) { r.forEach((p, i) => { const q = toPx(p); i ? P.lineTo(q[0], q[1]) : P.moveTo(q[0], q[1]); }); P.closePath(); }
  g.fill(P, 'evenodd');
  if (close_px > 0) { blurPass(close_px); putField(fieldOf(), 0.22); blurPass(close_px); putField(fieldOf(), 0.78); }   // closing
  if (smooth_px > 0) blurPass(smooth_px);
  const rings = marchingSquares(fieldOf(), W, H, 0.5).map(r => dpSimplify(r, simplify_px)).filter(r => r.length >= 3);
  const areas = rings.map(r => ringArea(r)), total = areas.reduce((a, b) => a + Math.abs(b), 0) || 1;
  const keep = rings.filter((r, i) => Math.abs(areas[i]) >= Math.max(total * min_island_pct / 100, min_island_px));   // raster px = screen px
  const polys = keep.map(r => [r.map(([px, py]) => [x0 + (px + 0.5 - pad) * upx, y1 - (py + 0.5 - pad) * upx])]);   // field sample i = pixel centre i + .5
  const out = polys.length ? polys : shape.polys;
  BLOCKS.set(key, out);
  return out;
}
// iso-contour rings of a scalar field (closed: the field is zero outside), linear edge interpolation; every segment is
// oriented the same way round the inside, so each edge id has exactly one successor and the rings close
export function marchingSquares(f, W, H, iso = 0.5) {
  const v = (x, y) => (x < 0 || y < 0 || x >= W || y >= H ? 0 : f[y * W + x]);
  const LW = W + 2, Hid = (x, y) => 2 * ((y + 1) * LW + x + 1), Vid = (x, y) => Hid(x, y) + 1;
  const next = new Map(), link = (a, b) => next.set(a, b);
  for (let y = -1; y < H; y++) for (let x = -1; x < W; x++) {
    const va = v(x, y), vb = v(x + 1, y), vc = v(x + 1, y + 1), vd = v(x, y + 1);
    const idx = (va >= iso ? 8 : 0) | (vb >= iso ? 4 : 0) | (vc >= iso ? 2 : 0) | (vd >= iso ? 1 : 0);
    if (idx === 0 || idx === 15) continue;
    const T = Hid(x, y), R = Vid(x + 1, y), B = Hid(x, y + 1), L = Vid(x, y);
    const mid = (va + vb + vc + vd) / 4 >= iso;
    switch (idx) {
      case 1: link(B, L); break; case 2: link(R, B); break; case 3: link(R, L); break; case 4: link(T, R); break;
      case 6: link(T, B); break; case 7: link(T, L); break; case 8: link(L, T); break; case 9: link(B, T); break;
      case 11: link(R, T); break; case 12: link(L, R); break; case 13: link(B, R); break; case 14: link(L, B); break;
      case 5: if (mid) { link(T, L); link(B, R); } else { link(T, R); link(B, L); } break;
      case 10: if (mid) { link(R, T); link(L, B); } else { link(L, T); link(R, B); } break;
    }
  }
  const P = (e) => { const k = e >> 1, x = (k % LW) - 1, y = Math.floor(k / LW) - 1;
    if (!(e & 1)) { const a = v(x, y), b = v(x + 1, y); return [x + (iso - a) / ((b - a) || 1e-9), y]; }
    const a = v(x, y), b = v(x, y + 1); return [x, y + (iso - a) / ((b - a) || 1e-9)]; };
  const rings = [], seen = new Set();
  for (const s of next.keys()) {
    if (seen.has(s)) continue;
    const r = []; let e = s;
    while (e != null && !seen.has(e)) { seen.add(e); r.push(P(e)); e = next.get(e); }
    if (r.length >= 3) rings.push(r);
  }
  return rings;
}
// Douglas-Peucker on a closed ring (px tolerance)
export function dpSimplify(r, tol) {
  if (r.length < 8 || tol <= 0) return r;
  let far = 0, fd = -1; for (let i = 1; i < r.length; i++) { const d = (r[i][0] - r[0][0]) ** 2 + (r[i][1] - r[0][1]) ** 2; if (d > fd) { fd = d; far = i; } }
  const dp = (pts) => {
    const keep = new Uint8Array(pts.length); keep[0] = keep[pts.length - 1] = 1;
    const st = [[0, pts.length - 1]];
    while (st.length) {
      const [a, b] = st.pop(); const A = pts[a], B = pts[b], dx = B[0] - A[0], dy = B[1] - A[1], L = Math.hypot(dx, dy) || 1e-9;
      let im = -1, dm = tol;
      for (let i = a + 1; i < b; i++) { const d = Math.abs((pts[i][0] - A[0]) * dy - (pts[i][1] - A[1]) * dx) / L; if (d > dm) { dm = d; im = i; } }
      if (im > 0) { keep[im] = 1; st.push([a, im], [im, b]); }
    }
    return pts.filter((_, i) => keep[i]);
  };
  const a = dp(r.slice(0, far + 1)), b = dp(r.slice(far).concat([r[0]]));
  return a.concat(b.slice(1, -1));
}
// scale one row's alpha of a region's table entry this frame (e.g. hide the white outline of islands under a block)
export function scaleRowAlpha(ctx, key, row, f) {
  const m = ctx.map.raw; if (!m.each) return;
  m.each(key, (t, c) => { const o = (row * t.W + c) * 4; t.data[o + 3] = Math.round(t.data[o + 3] * Math.max(0, Math.min(1, f))); t.dirty = true; });
}
// project shape polys (world) -> screen polys; minArea (px^2) drops islets (a 200 px block on a 5 px islet = a stick)
export function projectPolys(ctx, polys, minPx = 1.0, minArea = 0) {
  const out = polys.map(poly => poly.map(r => projectLine(ctx, r, minPx)));
  return minArea > 0 ? out.filter(poly => Math.abs(ringArea(poly[0])) >= minArea) : out;
}
// screen centroid + bbox of projected polys (outer rings)
export function screenBox(polys) {
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9, A = 0, cx = 0, cy = 0;
  for (const poly of polys) { const r = poly[0]; for (let i = 0, n = r.length; i < n; i++) { const p = r[i], q = r[(i + 1) % n], c = p[0] * q[1] - q[0] * p[1];
    A += c; cx += (p[0] + q[0]) * c; cy += (p[1] + q[1]) * c; x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]); x1 = Math.max(x1, p[0]); y1 = Math.max(y1, p[1]); } }
  return { x0, y0, x1, y1, cx: A ? cx / (3 * A) : (x0 + x1) / 2, cy: A ? cy / (3 * A) : (y0 + y1) / 2 };
}
// shared per-frame anchors for other devices (a numeral beside a block, a character on its top):
// ctx.scene.userData.anchors[id] = {top:{x,y}, right:{x,y}, left:{x,y}, depth, t}
export function publish(ctx, id, a) { const u = ctx.scene.userData; (u.anchors || (u.anchors = {}))[id] = a; }
// the block easing measured at ref 33.27-34.5: outExpo-like with 50 % at 1/6 of the rise, +2 % then settle back
export const eRise = x => (1 - Math.pow(2, -6 * Math.max(0, Math.min(1, x)))) / (1 - Math.pow(2, -6));
