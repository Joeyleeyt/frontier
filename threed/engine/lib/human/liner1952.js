// liner1952.js — SS United States (1952), drawn when ship.liner_1912 gets livery 'us_lines' (1952) or 'us_lines_2025'
// (the laid-up ship: faded funnels, rust, no boats). Added 2026-10-14 for the liner job (prod/LIVERY.md). Same contract as
// titanic.js buildTitanic (root/update/anchors/solid/fore/aft, the 269 m frame: root is scaled so -269 local = her stern).
// Built in true metres inside `inner`: stem tip at s 0 (deck), +Z forward, +X to port, Y up from the waterline, z = -s.
// Public facts: 990 ft (301.75 m) LOA, beam 101.5 ft, draft ~9.5 m, keel to funnel top 175 ft; two tear-drop funnels with
// horizontal fins, red / white band / blue top (75/10/15 forward, 70.8/11.7/17.5 aft, the aft one a little smaller);
// raked stem, cruiser stern, aluminium superstructure, 24 aluminium lifeboats, radar foremast, 4 screws.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { rng, clamp, lerp, smooth } from '../shared/util.js';
import { loadFont, text3dGeometry } from '../shared/text3d.js';
import { boatGeos } from './titanic.js';

const L = 301.75, HB = 15.45, T = 9.5, REF = 269, KZ = L / REF;
const Y0 = -T - 0.5, Y1 = 20;                                   // hull texture v range (m)
const V3 = (x, y, z) => new THREE.Vector3(x, y, z);
// ── the lines (metres) ──
export const yTop = (s) => (s < 120 ? 17.4 + 1.5 * (1 - s / 120) ** 2 : 17.4) - 2.5 * smooth((s - 243) / 12);   // hull top (white strake)
const yBW = (s) => (s < 110 ? 12.1 + 1.9 * (1 - s / 110) ** 2 : 12.1) - 0.5 * smooth((s - 243) / 12);          // black / white
const sStem = (y) => (y >= 0 ? (yTop(0) - y) * 0.25 : yTop(0) * 0.25 + 12 * (1 - Math.sqrt(Math.max(0, 1 - (y / T) ** 2))));
const sAft = (y) => (y >= 0 ? L - (yTop(L) - y) * 0.12 : L - yTop(L) * 0.12 - 34 * (1 - Math.sqrt(Math.max(0, 1 - (y / T) ** 2))));
export function yBot(s) {                                       // the underside at station s (keel, forefoot, stern run)
  const s0 = sStem(0), sa = sAft(0);
  if (s <= s0) return yTop(0) - s / 0.25;
  if (s < sStem(-T)) { const k = 1 - (s - s0) / 12; return -T * Math.sqrt(Math.max(0, 1 - k * k)); }
  if (s >= sa) return Math.min(yTop(L), (s - sa) / 0.12);
  if (s > sAft(-T)) { const k = 1 - (sa - s) / 34; return -T * Math.sqrt(Math.max(0, 1 - k * k)); }
  return -T;
}
function fBow(s, y) {
  const len = y > 0 ? lerp(92, 66, clamp(y / 19)) : lerp(92, 70, clamp(-y / T)), p = y > 0 ? lerp(1.7, 2.1, clamp(y / 19)) : 1.6;
  const u = clamp((s - sStem(y)) / len); return 1 - (1 - u) ** p;
}
function fStern(s, y) {
  const len = y > 0 ? lerp(66, 42, clamp(y / 15)) : lerp(66, 95, clamp(-y / T)), e = y > 4 ? 0.5 : lerp(0.5, 1.25, clamp((4 - y) / 13.5));
  const u = clamp((sAft(y) - s) / len); return Math.pow(1 - (1 - u) ** 2, e);
}
export const halfW = (s, y) => HB * fBow(s, y) * fStern(s, y);
// ── geometry helpers ──
function prep(g) {
  if (!g.attributes.uv) g.setAttribute('uv', new THREE.Float32BufferAttribute(new Float32Array(g.attributes.position.count * 2), 2));
  for (const k of Object.keys(g.attributes)) if (!['position', 'normal', 'uv'].includes(k)) g.deleteAttribute(k);
  if (!g.attributes.normal) g.computeVertexNormals();
  return g.index ? g.toNonIndexed() : g;
}
const box = (w, h, d, x, y, z, ry = 0) => { const g = new THREE.BoxGeometry(w, h, d); if (ry) g.rotateY(ry); g.translate(x, y, z); return g; };
function cylBetween(a, b, r0, r1 = r0, seg = 10) {
  const g = new THREE.CylinderGeometry(r1, r0, a.distanceTo(b), seg, 1, false);
  g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(V3(0, 1, 0), b.clone().sub(a).normalize()));
  const m = a.clone().add(b).multiplyScalar(0.5); g.translate(m.x, m.y, m.z); return g;
}
const range = (a, b, d) => { const r = []; for (let s = a; s < b - 1e-6; s += d) r.push(s); r.push(b); return r; };
function strip(ss, fn) {                                        // quad strip along s: fn(s) -> [p0, p1]
  const pos = [], uv = [], idx = [];
  ss.forEach((s) => { const [a, b] = fn(s); pos.push(a.x, a.y, a.z, b.x, b.y, b.z); uv.push(a.x, -a.z, b.x, -b.z); });
  for (let i = 0; i < ss.length - 1; i++) { const a = i * 2; idx.push(a, a + 2, a + 1, a + 1, a + 2, a + 3); }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2)); g.setIndex(idx); g.computeVertexNormals(); return g;
}
// a deckhouse: plan = rounded rectangle (elliptic front of length rf, aft end ra; 0 = square), extruded from y0 to y1
function house(s0, s1, y0, y1, hw, rf = 0, ra = 0) {
  const sh = new THREE.Shape(), N = 14, P = [];
  if (rf > 0) for (let i = 0; i <= N; i++) { const a = -Math.PI / 2 + Math.PI * i / N; P.push([hw * Math.sin(a), s0 + rf * (1 - Math.cos(a))]); }
  else P.push([-hw, s0], [hw, s0]);
  if (ra > 0) for (let i = 0; i <= N; i++) { const a = Math.PI / 2 + Math.PI * i / N; P.push([hw * Math.sin(a), s1 - ra * (1 + Math.cos(a))]); }
  else P.push([hw, s1], [-hw, s1]);
  sh.moveTo(P[0][0], P[0][1]); for (const [x, s] of P.slice(1)) sh.lineTo(x, s); sh.closePath();
  const g = new THREE.ExtrudeGeometry(sh, { depth: y1 - y0, bevelEnabled: false, curveSegments: 4 });
  g.rotateX(-Math.PI / 2); g.translate(0, y0, 0); return g;     // shape (x, s) -> (x, y0 + d, -s)
}
// ── paint (canvas): the hull side elevation, the funnel bands, grime ──
const COL = { black: '#111214', boot: '#8A2A1E', white: '#ECEAE3', red: '#B3241D', fwhite: '#EEECE6', blue: '#1C2A57' };
function canvas(w, h) { const c = document.createElement('canvas'); c.width = w; c.height = h; return [c, c.getContext('2d')]; }
function ctex(c, rep = null) {
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  if (rep) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(rep[0], rep[1]); } return t;
}
function hullTex(old, R) {                                      // u = s / L, v = (y - Y0) / (Y1 - Y0)
  const W = 8192, H = 1024, [c, g] = canvas(W, H), px = (s) => s / L * W, py = (y) => H - (y - Y0) / (Y1 - Y0) * H;
  const band = (lo, hi, col) => { g.fillStyle = col; g.beginPath();
    for (let i = 0; i <= 300; i++) { const s = i / 300 * L; g.lineTo(px(s), py(hi(s))); }
    for (let i = 300; i >= 0; i--) { const s = i / 300 * L; g.lineTo(px(s), py(lo(s))); } g.closePath(); g.fill(); };
  g.fillStyle = COL.boot; g.fillRect(0, 0, W, H);
  band(() => 0.45, () => 0.72, COL.white); band(() => 0.72, yBW, COL.black); band(yBW, () => Y1, COL.white);
  const mx = W / L, my = H / (Y1 - Y0);
  g.fillStyle = '#2B323B';                                      // the window row on the white strake
  for (let s = 60; s < 244; s += 2.0) { g.fillRect(px(s), py(yBW(s) + 3.7), 1.1 * mx, 0.95 * my); }
  g.fillStyle = '#2C2D30'; g.beginPath(); g.ellipse(px(9.5), py(14.6), 1.6 * mx, 1.2 * my, 0, 0, 7); g.fill();   // the anchor in its hawse pipe
  g.fillStyle = old ? '#3A332C' : '#26272B';                    // portholes on the black (rims catch the light)
  for (const yy of [6.2, 8.4, 10.4]) for (let s = 22; s < 268; s += 1.75) { if (R() < 0.15) continue; g.beginPath(); g.arc(px(s), py(yy), 0.2 * my, 0, 7); g.fill(); }
  if (old) {                                                    // 2025: rust runs, bare patches, a dirty strake
    for (let i = 0; i < 1500; i++) { const s = R() * L, y0 = 1 + R() * 17, len = (0.6 + R() * 5) * my;
      g.fillStyle = `rgba(${85 + R() * 35 | 0},${42 + R() * 20 | 0},${24 + R() * 12 | 0},${0.12 + R() * 0.33})`; g.fillRect(px(s), py(y0), 1 + R() * 2, len); }
    for (let i = 0; i < 170; i++) { const s = R() * L, y = 1 + R() * 18; g.fillStyle = `rgba(${80 + R() * 40 | 0},${45 + R() * 25 | 0},${28 + R() * 15 | 0},${0.1 + R() * 0.22})`;
      g.beginPath(); g.ellipse(px(s), py(y), (0.4 + R() * 2) * mx, (0.2 + R() * 0.9) * my, 0, 0, 7); g.fill(); }
    g.fillStyle = 'rgba(120,112,98,0.35)'; g.fillRect(0, 0, W, py(yBW(150) + 0.2));
  }
  return ctex(c);
}
// funnel: u = round the funnel, v = 0 base .. 1 top of the dome; bands red / white / blue at fW, fB
function funnelTex(old, fW, fB, R) {
  const W = 1024, H = 512, [c, g] = canvas(W, H), Y = (f) => H - f * H;
  if (!old) {
    g.fillStyle = COL.red; g.fillRect(0, Y(fW), W, H); g.fillStyle = COL.fwhite; g.fillRect(0, Y(fB), W, Y(fW) - Y(fB));
    g.fillStyle = COL.blue; g.fillRect(0, 0, W, Y(fB));
    for (let i = 0; i < 300; i++) { g.fillStyle = `rgba(0,0,0,${R() * 0.05})`; g.fillRect(R() * W, R() * H, 1 + R() * 2, 4 + R() * 40); }   // plate seams / soot
  } else {
    g.fillStyle = '#D6D2C9'; g.fillRect(0, 0, W, H);                       // primer showing through everywhere
    for (let i = 0; i < 520; i++) { const x = R() * W, y = Y(R() * fW), w = 3 + R() * 22, h = 10 + R() * 110;   // red paint left in runs and patches
      g.fillStyle = `rgba(${150 + R() * 40 | 0},${58 + R() * 30 | 0},${52 + R() * 25 | 0},${0.25 + R() * 0.4})`; g.fillRect(x, Math.min(y, Y(0) - h), w, h); }
    g.fillStyle = 'rgba(232,228,218,0.85)'; g.fillRect(0, Y(fB), W, Y(fW) - Y(fB));
    g.fillStyle = '#7E8B84'; g.fillRect(0, 0, W, Y(fB));                    // the blue cap faded to grey-green
    for (let i = 0; i < 500; i++) { g.fillStyle = `rgba(${90 + R() * 40 | 0},${70 + R() * 30 | 0},${55 + R() * 20 | 0},${R() * 0.35})`; g.fillRect(R() * W, R() * H, 1 + R() * 3, 6 + R() * 60); }
  }
  return ctex(c);
}
function grimeTex(R) {                                          // tiled, multiplies the white of the 2025 superstructure
  const [c, g] = canvas(512, 512); g.fillStyle = '#FFFFFF'; g.fillRect(0, 0, 512, 512);
  for (let i = 0; i < 700; i++) { g.fillStyle = `rgba(${120 + R() * 60 | 0},${85 + R() * 40 | 0},${55 + R() * 30 | 0},${R() * 0.3})`; g.fillRect(R() * 512, R() * 512, 1 + R() * 4, 5 + R() * 70); }
  for (let i = 0; i < 90; i++) { g.fillStyle = `rgba(110,95,80,${R() * 0.25})`; g.beginPath(); g.ellipse(R() * 512, R() * 512, 6 + R() * 40, 4 + R() * 25, 0, 0, 7); g.fill(); }
  return ctex(c, [1 / 9, 1 / 9]);
}

// ── the build ──
export async function buildLiner1952({ scene, renderer, tex = {}, ctx = null, breakS = null, funnels = 2, livery = 'us_lines', name = 'UNITED STATES', cutaway = null } = {}) {
  const t0 = performance.now(), R = rng(1952), old = /2025/.test(String(livery));
  const NF = Number.isFinite(+funnels) ? clamp(Math.round(+funnels), 0, 2) : 2;   // 0 = funnels lifted off (Mobile, Aug 2025)
  const boatsOn = !old;                                                             // her boats were sold off long before 2025
  const root = new THREE.Group(); root.name = 'us-liner'; scene.add(root);
  const inner = new THREE.Group(); inner.name = 'us-liner-m'; root.add(inner);
  inner.scale.set(1, 1, 1 / KZ); root.scale.set(1, 1, KZ);                         // -269 local (vehicles.js) = her stern
  const grime = old ? grimeTex(R) : null;
  const M = {
    hull: new THREE.MeshStandardMaterial({ map: hullTex(old, R), roughness: old ? 0.75 : 0.38, metalness: 0, side: THREE.DoubleSide }),
    white: new THREE.MeshStandardMaterial({ color: old ? 0xC9C4B8 : 0xEDEBE4, map: grime, roughness: old ? 0.8 : 0.5, side: THREE.DoubleSide }),
    deck: new THREE.MeshStandardMaterial({ color: old ? 0x5E5A52 : 0x7C7F78, roughness: 0.85, side: THREE.DoubleSide }),
    roof: new THREE.MeshStandardMaterial({ color: old ? 0x8E887C : 0xB9B6AC, roughness: 0.8, side: THREE.DoubleSide }),
    glass: new THREE.MeshStandardMaterial({ color: 0x0E1116, roughness: 0.12, metalness: 0.2, side: THREE.DoubleSide }),
    iron: new THREE.MeshStandardMaterial({ color: old ? 0x4A3A2E : 0x2A2B2D, roughness: 0.6, metalness: 0.3 }),
    alu: new THREE.MeshStandardMaterial({ color: 0xD9D9D4, roughness: 0.45, metalness: 0.15 }),
    bronze: new THREE.MeshStandardMaterial({ color: 0xA67C45, roughness: 0.35, metalness: 1 }),
  };
  const G = {}; const add = (k, g) => { (G[k] ||= []).push(prep(g)); };
  // hull shell: one lofted surface per side, from the white top down the side, round the bilge to the keel centreline
  const ST = []; for (let s = 0; s < L; ) { ST.push(s); s += s < 30 ? 0.5 : s < 90 ? 1.2 : s < 230 ? 3 : s < 270 ? 1.5 : 0.6; } ST.push(L);
  const SEC = []; for (let k = 0; k <= 22; k++) SEC.push([lerp(1, -5.5, k / 22), 1, k === 0 ? 'top' : null]);   // [y | yFrac marker, xFrac]
  for (let k = 1; k <= 6; k++) { const a = k / 6 * Math.PI / 2; SEC.push([-5.5 - 4 * Math.sin(a), (HB - 4 + 4 * Math.cos(a)) / HB]); }
  for (let k = 1; k <= 4; k++) SEC.push([-T, (HB - 4) / HB * (1 - k / 4)]);
  const secY = (k, s) => (k <= 22 ? lerp(yTop(s), -5.5, k / 22) : SEC[k][0]);
  for (const sd of [1, -1]) {
    const pos = [], uv = [], idx = [], NR = SEC.length;
    for (const s of ST) {
      const yb = yBot(s);
      for (let k = 0; k < NR; k++) {
        const y = Math.max(secY(k, s), yb), x = sd * HB * SEC[k][1] * fBow(s, y) * fStern(s, y);
        pos.push(x, y, -s); uv.push(s / L, (y - Y0) / (Y1 - Y0));
      }
    }
    for (let i = 0; i < ST.length - 1; i++) for (let k = 0; k < NR - 1; k++) { const a = i * NR + k, b = a + 1, c = a + NR, d = c + 1; if (sd > 0) idx.push(a, b, c, b, d, c); else idx.push(a, c, b, b, c, d); }   // outward front faces
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2)); g.setIndex(idx); g.computeVertexNormals();
    const m = new THREE.Mesh(g, M.hull); m.name = 'us-hull'; inner.add(m);
  }
  // weather decks (inside a 1.05 m bulwark) + the white inner face of the bulwark
  const dk = (s) => yTop(s) - 1.05, wIn = (s) => Math.max(0, halfW(s, yTop(s)) - 0.25);
  add('deck', strip(range(sStem(dk(1)) + 0.3, L - 0.8, 0.8), (s) => [V3(wIn(s), dk(s), -s), V3(-wIn(s), dk(s), -s)]));
  for (const sd of [1, -1]) add('white', strip(range(1.2, L - 1.2, 1.0), (s) => [V3(sd * wIn(s), dk(s), -s), V3(sd * wIn(s), yTop(s), -s)]));
  // ── the superstructure (white aluminium): stepped tiers, rounded fronts, the boats outboard under the boat-deck edge ──
  const FUN = [{ s: 105.5, a: 9.4, b: 7.2, top: 43.7, fW: 0.75, fB: 0.85 }, { s: 167, a: 9.0, b: 6.9, top: 43.3, fW: 0.708, fB: 0.825 }].slice(0, NF);
  const TIER = [[58, 222, 16.3, 20.3, HB - 2.4, 10, 0], [60, 219, 20.3, 23.0, HB - 3.3, 9, 0], [63, 212, 23.35, 25.6, 9.2, 7, 6],
    [64, 77, 25.6, 27.9, 9.6, 5, 0], [222, 250, 13.8, 20.0, 12.5, 0, 7], [219, 236, 20.0, 22.6, 10, 0, 5], [262, 288, 13.8, 17.0, 8, 3, 7]];
  for (const t of TIER) add('white', house(...t));
  add('white', house(61, 218, 23.0, 23.35, HB - 2.9, 9, 2));                          // the boat-deck edge (the boats stay visible from above)
  for (const F of [{ s: 105.5 }, { s: 167 }]) add('white', house(F.s - 11.5, F.s + 11.5, 25.6, 27.6, 8.0, 6, 6));   // funnel casings
  add('white', box(2 * (HB + 0.3), 0.4, 2.6, 0, 25.8, -67.6)); add('white', box(2 * (HB + 0.3), 1.1, 0.25, 0, 26.55, -66.4));   // bridge wings
  for (const sd of [1, -1]) add('white', box(1.8, 2.2, 2.6, sd * (HB - 0.6), 27.1, -67.6));                            // wing cabs
  // forecastle and well-deck gear
  add('white', box(2 * wIn(34) * 0.92, 1.5, 0.35, 0, dk(34) + 0.75, -34));          // breakwater
  add('white', box(7, 2.5, 4.5, 0, dk(40) + 1.25, -40.5));                          // winch house
  for (const s of [47, 54]) add('roof', box(6.5, 0.8, 4.6, 0, dk(s) + 0.4, -s));    // hatches
  for (const sd of [1, -1]) { add('iron', box(1.6, 1.0, 2.4, sd * 2.4, dk(11) + 0.5, -11)); for (const s of [7, 18, 27]) add('iron', new THREE.CylinderGeometry(0.22, 0.25, 0.7, 10).translate(sd * (wIn(s) - 0.8), dk(s) + 0.35, -s)); }
  // masts: the radar foremast (lifted off with the funnels in Aug 2025), kingposts fore and aft, the stern staff
  const MASTS = [];
  const post = (s, y0, y1, r0, r1, mat = 'white') => { add(mat, cylBetween(V3(0, y0, -s), V3(0, y1, -s), r0, r1, 14)); MASTS.push([s, y0, y1, r0]); };
  if (NF > 0) {
    post(80, 25.6, 47.5, 0.75, 0.3);
    add('white', new THREE.CylinderGeometry(1.8, 1.8, 0.25, 20).translate(0, 35.5, -80)); add('white', new THREE.CylinderGeometry(1.3, 1.3, 0.22, 20).translate(0, 41, -80));
    add('white', box(7, 0.22, 0.22, 0, 43, -80)); add('iron', box(3.6, 0.5, 0.35, 0, 41.8, -80.2));
    for (const [x, s2] of [[8.5, 72], [-8.5, 72], [7, 90], [-7, 90]]) add('iron', cylBetween(V3(0, 42.5, -80), V3(x, 25.7, -s2), 0.03, 0.03, 4));
  }
  post(44, dk(44), 31, 0.45, 0.32); post(51.5, dk(51.5), 30.5, 0.45, 0.32); post(237, 20.0, 33, 0.48, 0.32); post(300.2, yTop(300), 21.5, 0.09, 0.06);
  add('white', cylBetween(V3(0, 20.5, -44), V3(0, 27.5, -33.5), 0.24, 0.16, 8)); add('white', cylBetween(V3(0, 20.5, -51.5), V3(0, 27, -60.5), 0.24, 0.16, 8));
  add('white', cylBetween(V3(0, 21.5, -237), V3(0, 27.5, -228), 0.24, 0.16, 8)); add('white', cylBetween(V3(0, 21.5, -237), V3(0, 27, -247), 0.24, 0.16, 8));
  // windows (dark glass quads): promenade, boat deck, sun deck, the curved fronts
  const WIN = [], winAt = (p, n, w, h) => WIN.push(new THREE.Matrix4().compose(p, new THREE.Quaternion().setFromUnitVectors(V3(0, 0, 1), n), V3(w, h, 1)));
  for (const sd of [1, -1]) {
    for (let s = 70; s < 216; s += 2.4) winAt(V3(sd * (HB - 2.4 + 0.03), 18.4, -s), V3(sd, 0, 0), 1.9, 1.6);
    for (let s = 66; s < 215; s += 2.6) winAt(V3(sd * (HB - 3.3 + 0.03), 21.7, -s), V3(sd, 0, 0), 1.2, 1.1);
    for (let s = 75; s < 206; s += 3.0) winAt(V3(sd * 9.23, 24.5, -s), V3(sd, 0, 0), 1.0, 0.9);
  }
  const front = (s0, rf, hw, y, w, h, n) => { for (let i = 0; i <= n; i++) { const a = (-70 + 140 * i / n) * Math.PI / 180;
    const nn = V3(rf * Math.sin(a), 0, hw * Math.cos(a)).normalize(); winAt(V3(hw * Math.sin(a), y, -(s0 + rf * (1 - Math.cos(a)))).addScaledVector(nn, 0.04), nn, w, h); } };
  front(58, 10, HB - 2.4, 18.4, 1.9, 1.6, 12); front(60, 9, HB - 3.3, 21.7, 1.3, 1.1, 12); front(64, 5, 9.6, 26.9, 1.3, 1.0, 14);
  { const im = new THREE.InstancedMesh(new THREE.PlaneGeometry(1, 1), M.glass, WIN.length); WIN.forEach((m, i) => im.setMatrixAt(i, m)); im.name = 'us-windows'; inner.add(im); }
  // ── 24 aluminium lifeboats (12 a side) in gravity davits; 2025: the davit arms only ──
  const DAVITS = [], BOAT_S = Array.from({ length: 12 }, (_, i) => 90.5 + i * 11);
  for (const sd of [1, -1]) BOAT_S.forEach((s, i) => {
    for (const e of [-3.7, 3.7]) add('white', cylBetween(V3(sd * (HB - 3.5), 20.3, -s + e), V3(sd * (HB - 1.4), 22.95, -s + e), 0.17, 0.13, 8));
    DAVITS.push({ name: `boat_${sd > 0 ? 'port' : 'starboard'}_${i + 1}`, s, side: sd, deckY: 20.3, outX: sd * (HB - 1.4), inX: sd * (HB - 1.75) });
  });
  if (boatsOn) {
    const BG = boatGeos(9.6, 3.0, 1.3), n = BOAT_S.length * 2, mt = new THREE.Matrix4(), q = new THREE.Quaternion(), one = V3(1, 1, 1);
    const bm = { hull: new THREE.MeshStandardMaterial({ color: 0xD9DAD6, roughness: 0.45, metalness: 0.15 }), cover: new THREE.MeshStandardMaterial({ color: 0x9C9D97, roughness: 0.9 }) };
    const ims = [new THREE.InstancedMesh(BG.hull, bm.hull, n), new THREE.InstancedMesh(BG.cover, bm.cover, n), new THREE.InstancedMesh(BG.gun, bm.hull, n)];
    let i = 0; for (const sd of [1, -1]) for (const s of BOAT_S) { mt.compose(V3(sd * (HB - 1.75), 20.25, -s), q, one); for (const im of ims) im.setMatrixAt(i, mt); i++; }
    ims.forEach((im, k) => { im.name = ['us-boats-hull', 'us-boats-cover', 'us-boats-gun'][k]; inner.add(im); });
  }
  // ── the funnels: tear-drop plan, raked 6 deg, red / white band / blue domed cap, horizontal fins at the back ──
  const RAKE = Math.tan(6 * Math.PI / 180), SLOPE = 0.05, FB0 = 27.0, DOME = 1.4;
  const finMat = new THREE.MeshStandardMaterial({ color: old ? 0x7E8B84 : 0x1C2A57, roughness: 0.55, side: THREE.DoubleSide });
  FUN.forEach((F, fi) => {
    const yR = F.top - DOME, H = F.top - 27.6, hB = 27.6 + F.fB * H, hW = 27.6 + F.fW * H;
    const vOf = (h) => (h - FB0) / (F.top - FB0), NS = 72;
    const plan = (th) => [F.a * Math.cos(th), F.b * Math.sin(th) * (1 - 0.16 * Math.max(0, -Math.cos(th)))];   // [fore, port]
    const rows = []; for (let h = FB0; h < yR - 1e-6; h += 0.5) rows.push([h, 1]); rows.push([yR, 1]);
    for (let k = 1; k <= 7; k++) { const p = k / 7 * Math.PI / 2; rows.push([yR + DOME * Math.sin(p), k === 7 ? 0.001 : Math.cos(p)]); }
    const pos = [], uv = [], idx = [];
    for (const [h, rf] of rows) for (let j = 0; j <= NS; j++) {
      const th = j / NS * Math.PI * 2, [zf, xp] = plan(th), sc = F.s + (Math.min(h, yR) - FB0) * RAKE;
      pos.push(xp * rf, h + SLOPE * zf * rf, -(sc - zf * rf)); uv.push(j / NS, vOf(h));
    }
    const NR = rows.length; for (let r = 0; r < NR - 1; r++) for (let j = 0; j < NS; j++) { const a = r * (NS + 1) + j, b = a + 1, c = a + NS + 1, d = c + 1; idx.push(a, c, b, b, c, d); }
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2)); g.setIndex(idx);
    g.computeVertexNormals();
    { const N = g.attributes.normal; for (let r = 0; r < NR; r++) { const a = r * (NS + 1), b = a + NS; const n = V3(N.getX(a) + N.getX(b), N.getY(a) + N.getY(b), N.getZ(a) + N.getZ(b)).normalize(); N.setXYZ(a, n.x, n.y, n.z); N.setXYZ(b, n.x, n.y, n.z); } }   // close the seam
    const fm = new THREE.MeshStandardMaterial({ map: funnelTex(old, vOf(hW), vOf(hB), R), roughness: old ? 0.8 : 0.45, side: THREE.DoubleSide });
    const fmesh = new THREE.Mesh(g, fm); fmesh.name = 'us-funnel-' + (fi + 1); inner.add(fmesh);
    // fins: one each side, rooted on the after flanks at the top of the white band, running aft past the funnel, drooping 8 deg
    const sc = F.s + (hB - FB0) * RAKE, wAt = (d) => { const th = Math.acos(clamp(-d / F.a, -1, 1)); return plan(th)[1]; };
    for (const sd of [1, -1]) {
      const P = [[0.2 * F.a, wAt(0.2 * F.a) - 0.3], [F.a + 2.8, 0.35], [F.a + 2.8, 1.35], [0.35 * F.a, wAt(0.35 * F.a) + 1.8]];
      const sh = new THREE.Shape(); sh.moveTo(P[0][1], P[0][0]); for (const [d, x] of P.slice(1)) sh.lineTo(x, d); sh.closePath();
      const fg = new THREE.ExtrudeGeometry(sh, { depth: 0.45, bevelEnabled: false }); fg.rotateX(-Math.PI / 2);   // (x, d) -> (x, y, -d)
      const pa = fg.attributes.position;
      for (let v = 0; v < pa.count; v++) { const d = -pa.getZ(v); pa.setXYZ(v, sd * pa.getX(v), pa.getY(v) + hB - 0.2 - SLOPE * d - Math.tan(8 * Math.PI / 180) * Math.max(0, d - 0.2 * F.a), -(sc + d)); }
      fg.computeVertexNormals(); const fn = new THREE.Mesh(fg, finMat); fn.name = 'us-fin'; inner.add(fn);
    }
  });
  if (NF === 0) for (const s of [105.5, 167]) add('iron', house(s - 8.5, s + 8.5, 27.6, 27.75, 6.2, 5, 5));   // the cut funnel openings, plated over
  // ── four screws (two 4-blade outboard, two 5-blade inboard) and the rudder ──
  const PROPS = [];
  for (const [x, s, y, nb] of [[9.6, 276, -5.6, 4], [-9.6, 276, -5.6, 4], [3.3, 287, -5.9, 5], [-3.3, 287, -5.9, 5]]) {
    const pg = new THREE.Group(); pg.position.set(x, y, -s); pg.name = 'us-screw'; inner.add(pg); PROPS.push([pg, Math.sign(x)]);
    pg.add(new THREE.Mesh(new THREE.SphereGeometry(0.7, 14, 10).scale(1, 1, 1.6), M.bronze));
    for (let k = 0; k < nb; k++) { const bl = new THREE.Mesh(new THREE.SphereGeometry(1, 14, 8).scale(0.9, 1.35, 0.1).translate(0, 1.6, 0), M.bronze); const bg = new THREE.Group(); bg.rotation.z = k / nb * Math.PI * 2; bl.rotation.y = 0.45; bg.add(bl); pg.add(bg); }
    add('iron', cylBetween(V3(x, y, -s + 0.6), V3(x * 0.8, y + 0.4, -s + 40), 0.38, 0.38, 10));
  }
  add('iron', box(0.6, 8.5, 6.5, 0, -4.8, -295.5));
  // ── her name on both bows (white sans capitals) ──
  try { await loadFont('Inter', new URL('../../fonts/Inter-Bold.ttf', import.meta.url).href); } catch (e) { console.warn('font', e); }
  const NAME = String(name || 'UNITED STATES').toUpperCase().slice(0, 16), capH = 1.25, pitch = 1.42, s0n = 17;
  const nameMat = new THREE.MeshStandardMaterial({ color: old ? 0xC8C2B4 : 0xF2F0EA, roughness: 0.5 });
  for (const sd of [1, -1]) for (let i = 0; i < NAME.length; i++) {
    if (NAME[i] === ' ') continue;
    const s = s0n + (sd > 0 ? i : NAME.length - 1 - i) * pitch, y = yBW(s) - 1.4 - capH, e = 0.05;
    const Wy = (halfW(s, y + e) - halfW(s, y - e)) / (2 * e), Ws = (halfW(s + e, y) - halfW(s - e, y)) / (2 * e);
    const n = V3(sd, -Wy, Ws).normalize(), ya = V3(0, 1, 0).addScaledVector(n, -n.y).normalize(), xa = ya.clone().cross(n).normalize();
    const g = text3dGeometry(NAME[i], { font: '700 256px Inter', height: capH, depth: 0.03, bevel: 0.01, bevelSegments: 1 });
    const mm = new THREE.Mesh(g, nameMat); mm.matrixAutoUpdate = false; mm.name = 'us-name';
    mm.matrix.makeBasis(xa, ya, n).setPosition(V3(sd * halfW(s, y), y, -s).addScaledVector(n, 0.06)); inner.add(mm);
  }
  // ── the cutaway: one side sectioned away along the centreline; decks, bulkheads and the machinery in two engine rooms
  //    (four boilers each, the four geared turbines on four shafts); kept honest: the cut half shows half of everything ──
  let CUT = null;
  if (cutaway) {
    const keepPort = (cutaway.side ?? 'starboard') !== 'port', sk = keepPort ? 1 : -1;
    const iM = { bulk: new THREE.MeshStandardMaterial({ color: 0x2B2F35, roughness: 0.85, side: THREE.DoubleSide }), dk: new THREE.MeshStandardMaterial({ color: 0x9C9B96, roughness: 0.9, side: THREE.DoubleSide }),
      boil: new THREE.MeshStandardMaterial({ color: 0x9AA2AC, roughness: 0.6, metalness: 0.2 }), turb: new THREE.MeshStandardMaterial({ color: 0x7FA08A, roughness: 0.5, metalness: 0.3 }),
      shaft: new THREE.MeshStandardMaterial({ color: 0xA9A9A6, roughness: 0.3, metalness: 0.9 }) };
    const IG = { bulk: [], dk: [], boil: [], turb: [], shaft: [] }, put = (k, g) => IG[k].push(prep(g));
    for (const y of [-6.8, -2.2, 1.6, 5.0, 8.4, 11.8, 14.6]) {
      const ss = range(2, L - 2, 1.5).filter((s) => yBot(s) < y - 0.3);
      if (ss.length > 2) put('dk', strip(ss, (s) => [V3(0, y, -s), V3(sk * halfW(s, y) * 0.985, y, -s)]));
    }
    for (const s of [18, 40, 62, 84, 110, 141, 147, 178, 200, 224, 248, 270]) put('bulk', strip(range(yBot(s) + 0.05, dk(s), 0.5), (y) => [V3(0, y, -s), V3(sk * halfW(s, y) * 0.985, y, -s)]));
    for (const [sA, ts] of [[112, [9.2, -9.2]], [149, [3.2, -3.2]]]) {                 // forward and aft engine rooms
      for (const x of [4.6, -4.6]) for (const ds of [4, 11]) put('boil', box(4.0, 7.0, 5.5, x, -5.3, -(sA + ds)));
      for (const x of ts) { put('turb', new THREE.CylinderGeometry(1.7, 1.7, 7, 18).rotateX(Math.PI / 2).translate(x, -6.6, -(sA + 21))); put('turb', box(3.6, 3.2, 3.2, x, -6.9, -(sA + 26.5)));
        const sp = Math.abs(x) > 6 ? 276 : 287; put('shaft', cylBetween(V3(x, -6.6, -(sA + 28)), V3(Math.sign(x) * (Math.abs(x) > 6 ? 9.6 : 3.3), -5.7, -sp + 0.8), 0.3, 0.3, 10)); }
    }
    const cutG = new THREE.Group(); cutG.name = 'us-cutaway'; inner.add(cutG);
    for (const [k, list] of Object.entries(IG)) if (list.length) cutG.add(new THREE.Mesh(mergeGeometries(list, false), iM[k]));
    CUT = { plane: new THREE.Plane(), keepPort, raise: +cutaway.raise || 0 };
    M.hull.onBeforeCompile = (sh) => { sh.fragmentShader = sh.fragmentShader.replace('#include <map_fragment>', '#include <map_fragment>\n if (!gl_FrontFacing) diffuseColor.rgb = vec3(0.55, 0.57, 0.6);'); };
    M.hull.customProgramCacheKey = () => 'us-liner-hull-cut';
    if (renderer) renderer.localClippingEnabled = true;
  }
  // merge the static geometry per material
  for (const [k, list] of Object.entries(G)) { const g = mergeGeometries(list, false); if (!g) { console.warn('[liner1952] merge failed', k); continue; } const m = new THREE.Mesh(g, M[k]); m.name = 'us-' + k; inner.add(m); }
  // ── foam: bow wave climbing the stem and the wash along the side (a lit, transparent standard material) ──
  const foamU = { uFoam: { value: tex.foam || null }, uFlow: { value: 0 }, uStrength: { value: 0 } };
  const foamMat = new THREE.MeshStandardMaterial({ color: 0xF2F4F6, roughness: 0.9, transparent: true, depthWrite: false, side: THREE.DoubleSide });
  foamMat.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, foamU);
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute vec3 aF; attribute vec2 aU; varying vec3 vF; varying vec2 vU;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvF = aF; vU = aU;');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nuniform sampler2D uFoam; uniform float uFlow; uniform float uStrength; varying vec3 vF; varying vec2 vU;')
      .replace('#include <alphamap_fragment>', `#include <alphamap_fragment>
        { vec2 p = vec2(vU.x + uFlow, vU.y);
          float a1 = texture2D(uFoam, vec2(p.x * 0.028, p.y * 0.16 + vU.x * 0.004)).r, a2 = texture2D(uFoam, vec2(p.x * 0.12 + 0.37, p.y * 0.3 + 0.21)).r;
          float a3 = texture2D(uFoam, vec2(p.x * 0.012 * (1.0 + vF.z), p.y * 0.05 + 0.6)).g, f = a1 * 0.62 + a2 * 0.5 + a3 * 0.35;
          float th = mix(1.1, 0.42, vF.x), fo = smoothstep(th, th + 0.22, f) * clamp(vF.x * 1.4, 0.0, 1.0);
          fo = max(fo, smoothstep(0.85, 1.0, vF.x) * 0.8 * smoothstep(0.45, 0.8, a1 + a2 * 0.4));
          diffuseColor.a *= fo * 0.95 * uStrength; }`);
  };
  foamMat.customProgramCacheKey = () => 'us-liner-foam';
  const FG = [], s0w = sStem(0);
  const ribbon = (ss, J, fn) => { const pos = [], au = [], af = [], idx = [];
    ss.forEach((s) => { for (let j = 0; j <= J; j++) { const r = fn(s, j / J); pos.push(r.p.x, r.p.y, r.p.z); au.push(r.u, r.v); af.push(...r.f); } });
    for (let i = 0; i < ss.length - 1; i++) for (let j = 0; j < J; j++) { const a = i * (J + 1) + j, b = a + 1, c = a + J + 1, d = c + 1; idx.push(a, c, b, b, c, d); }
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3)); g.setAttribute('aU', new THREE.Float32BufferAttribute(au, 2));
    g.setAttribute('aF', new THREE.Float32BufferAttribute(af, 3)); g.setIndex(idx); g.computeVertexNormals(); FG.push(g); };
  for (const sd of [1, -1]) {
    ribbon(range(s0w, s0w + 55, 0.5), 10, (s, v) => { const d = s - s0w, hIn = 0.3 + 2.6 * Math.exp(-d / 7), out = 0.6 + 0.24 * d;
      const y = hIn * Math.pow(1 - v, 1.7) + 0.4 * Math.sin(Math.PI * v) * Math.exp(-d / 22), w = halfW(s, Math.min(y, hIn));
      return { p: V3(sd * (w + 0.06 + v * out), y + 0.03, -s), u: s, v: v * out, f: [clamp(0.95 - v * 0.85 - d / 70, 0, 1), 0, 0.2] }; });
    ribbon(range(s0w + 20, 297, 1.2), 6, (s, v) => { const w = 8 + (s > 255 ? (s - 255) * 0.3 : 0), k = 0.75 * (1 - smooth((s - 30) / 60)) + 0.42 + (s > 262 ? 0.3 : 0);
      return { p: V3(sd * (halfW(s, 0.05) + 0.1 + v * w), 0.05, -s), u: s, v: v * w, f: [clamp(k * (1 - v * 0.9), 0, 1), 0, 1] }; });
  }
  const foam = new THREE.Mesh(mergeGeometries(FG, false), foamMat); foam.renderOrder = 2; foam.frustumCulled = false; foam.name = 'us-foam'; foam.userData.noQA = true; inner.add(foam);
  inner.traverse((o) => { o.castShadow = true; o.receiveShadow = true; }); foam.castShadow = false;
  // ── named points (the liner_1912 set, in true metres inside `inner`) ──
  const anchors = {}, A = (nm, x, y, s) => { const o = new THREE.Object3D(); o.name = 'anchor:' + nm; o.position.set(x, y, -s); inner.add(o); anchors[nm] = o; return o; };
  A('midship', 0, 0, L / 2); A('bow', 0, yTop(5) + 0.6, 5); A('forecastle', 0, dk(22) + 1.6, 22); A('crows_nest', 0, 36.6, 80.6); A('well_deck', 0, dk(48) + 1.6, 48);
  A('bridge', 0, 27.9, 66); A('bridge_wing', HB - 0.6, 27.6, 67.6); A('bridge_wing_starboard', -(HB - 0.6), 27.6, 67.6);
  A('boat_deck', HB - 2.0, 23.35 + 1.7, 140); A('boat_deck_starboard', -(HB - 2.0), 23.35 + 1.7, 140); A('stern_deck', 0, dk(282) + 1.7, 282); A('stern', 0, yTop(298) + 1.2, 298);
  FUN.forEach((F, i) => A('funnel_' + (i + 1), 0, F.top, F.s + (F.top - FB0) * RAKE));
  for (const d of DAVITS) A(d.name, d.outX, 23.0, d.s);
  const deckOf = { bow: [-0.6, 'bow'], forecastle: [-1.6, 'bow'], bridge: [-1.9, 'bow'], bridge_wing: [-1.7, 'bow'], bridge_wing_starboard: [-1.7, 'bow'], well_deck: [-1.6, 'bow'],
    boat_deck: [-1.7, 'out'], boat_deck_starboard: [-1.7, 'out'], stern_deck: [-1.7, 'stern'], stern: [-1.2, 'stern'] };
  for (const [nm, o] of Object.entries(anchors)) { const d = deckOf[nm]; if (d) Object.assign(o.userData, { floor: d[0], face: d[1], offset: [0, 0], stand: true }); else o.userData.stand = false; }
  if (CUT) inner.traverse((o) => { if (!o.material) return; for (const m of (Array.isArray(o.material) ? o.material : [o.material])) { m.clippingPlanes = [CUT.plane]; m.clipShadows = false; if (!m.transparent) m.side = THREE.DoubleSide; m.needsUpdate = true; } });
  let fore = null, aft = null;                                   // sinking is not drawn for her; empty halves keep the contract
  if (breakS != null) { fore = new THREE.Group(); aft = new THREE.Group(); fore.matrixAutoUpdate = aft.matrixAutoUpdate = false; root.add(fore, aft); }
  // the hull as a solid for the camera probe: root-local point (z scaled: s = -z * KZ) -> top of the solid there, or 0
  function solid(x, y, z, m = 0.6) {
    const s = -z * KZ, ax = Math.abs(x), lift = liftNow(); y -= lift;
    if (s < -m - 1 || s > L + m || y < -T - m || y > 49 + m) return 0;
    for (const F of FUN) if (y > 25.6 - m && y < F.top + m) { const sc = F.s + (y - FB0) * RAKE, dx = ax / (F.b + 1.8 + m), ds = (s - sc - 1.8) / (F.a + 2.6 + m); if (dx * dx + ds * ds < 1) return F.top + lift; }
    for (const [ms, y0, top, r] of MASTS) if (y < top + m && y > y0 - m && Math.hypot(ax, s - ms) < r + 0.3 + m) return top + lift;
    const sc = clamp(s, 0, L); let top = yTop(sc);
    const inT = (a, b, hw, h) => { if (sc > a - m && sc < b + m && ax < hw + m) top = Math.max(top, h); };
    inT(58, 222, HB - 0.3, 23.35); inT(63, 212, 9.2, 25.6); inT(64, 77, 9.6, 27.9); inT(66, 69, HB + 0.3, 27.6); inT(222, 250, 12.5, 20.0); inT(219, 236, 10, 22.6); inT(262, 288, 8, 17.0);
    for (const fs of [105.5, 167]) inT(fs - 11.5, fs + 11.5, 8, 27.6);
    if (y > top + m || y < yBot(sc) - m) return 0;
    if (ax > Math.max(halfW(sc, clamp(y, -T, yTop(sc))), top > yTop(sc) ? HB : 0) + m) return 0;
    return top + lift;
  }
  // ── per frame: placed from s.titanic {x, z (the stem), y, heading, roll, speed}; a slow pitch and heave about midship ──
  const findW = () => [ctx?.water, ctx?.ground?.water, ctx?.world?.water].find((w) => w && typeof w.addWake === 'function');
  const wakeS = { x: 0, z: 0, dx: 0, dz: 1, strength: 0, length: 600 }; let wakeOn = false;
  let rest;                                                      // no sea in the world (the reef-plan seabed): she rests on the ground, keel 0.8 m in the sand
  const liftNow = () => (CUT ? CUT.raise : 0) + (rest || 0);
  function update(clock, t, e, s) {
    const st = s.titanic, v = Math.max(0, st.speed ?? 0), hd = st.heading, c = L / 2;
    if (rest === undefined) rest = !findW() && ctx?.ground && typeof ctx.ground.height === 'function' ? ctx.ground.height(st.x - Math.sin(hd) * c, st.z - Math.cos(hd) * c) + T - 0.8 : null;
    const lift = liftNow();
    const wk = clamp(((ctx && ctx.wind && ctx.wind.speed) || 3) / 12), ph = clock * 2 * Math.PI / 9.5 + 0.7;
    const calm = rest != null ? 0 : 1, p = calm * (0.15 + 0.85 * wk) * Math.PI / 180 * Math.sin(ph), heave = calm * (0.1 + 0.6 * wk) * Math.sin(ph - 1.2), k = 1 - Math.cos(p);
    root.rotation.order = 'YXZ'; root.rotation.set(p, hd, st.roll || 0);
    root.position.set(st.x - c * Math.sin(hd) * k, (st.y ?? 0) + heave + lift - c * Math.sin(p), st.z - c * Math.cos(hd) * k);
    root.updateMatrixWorld(true);
    for (const [g, sg] of PROPS) g.rotation.z = sg * clock * Math.PI * 2 * 2.2 * clamp(v / 15, 0, 1.3);
    foamU.uFlow.value = -v * clock; foamU.uStrength.value = clamp(v / 9, 0, 1);
    if (CUT) CUT.plane.setFromNormalAndCoplanarPoint(V3(CUT.keepPort ? 1 : -1, 0, 0).transformDirection(root.matrixWorld), V3(0, 0, 0).applyMatrix4(root.matrixWorld));
    if (!wakeOn && v > 0.3) { const W = findW(); if (W) { W.addWake(() => wakeS); wakeOn = true; } }
    Object.assign(wakeS, { x: st.x, z: st.z, dx: Math.sin(hd), dz: Math.cos(hd), strength: clamp(v / 40, 0, 0.45), length: 200 + 15 * v });
  }
  const hideBoat = () => {};                                     // no boat-lowering scenes for her
  root.userData.titanic = { hideBoat, anchors };
  console.log('[liner1952] built', Math.round(performance.now() - t0), 'ms', livery, 'funnels', NF, 'boats', boatsOn ? 24 : 0, CUT ? 'cutaway' : '');
  return { root, update, LAMPS: [], figs: [], M, anchors, solid, fore, aft, wake: null, davits: DAVITS, breakS, hideBoat, kz: KZ, kxy: 1, length: L, beam: 2 * HB, funnels: NF };
}
