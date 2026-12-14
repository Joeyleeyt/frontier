// airliner737.js — the Boeing 737 MAX 8 in white clay, inside and out (incident reconstructions, 7 Oct 2026):
//   aircraft.b737           the exterior: 39.5 m fuselage, the 737 nose with its six flight-deck windows, cabin windows and
//                           doors, 25-degree swept wings with the split-tip (AT) winglets, CFM LEAP-1B nacelles with chevron
//                           exhausts, the tailplane, the fin with its dorsal fillet. Flies along `heading` at `speed` m/s at
//                           `alt` m; `keys` [{t, alt, pitch, roll}] ease its altitude (m), nose angle and bank (deg) — a dive
//                           is the altitude falling on the keys with the nose down.
//   interior.flight_deck    the 737 flight deck: glareshield + MCP, five display units, the overhead panel, the centre
//                           pedestal with the two thrust levers and the black trim wheels, two pilot seats, control columns
//                           with yokes, side consoles, the flight-deck door behind the seats (`door` closed|open, or [{t, open}]),
//                           daylight through the six windows.
//   interior.airliner_cabin the single-aisle economy cabin: 3-3 seats at a 30-inch pitch, overhead bins, windows, the forward
//                           bulkhead with the flight-deck door at the front (+Z end), passengers seated (`fill`), any pale blue.
// Everybody in these sets is a clay mannequin, white or pale blue (`people`):
//   {seat: 'captain'|'fo'|'jump' | row: n, seat: 'A'..'F' | at: [x, z], heading, pose, poses: [{t, pose}], color,
//    path: [[x, z], ...] (walks/runs it from `start` at `speed`), toward: [x, z] (lunge / reach / point direction)}
// Poses: stand, sit, fly (hands on the yoke), sit_turn (looks back), lunge (half out of the seat, reaching across), block
// (twists away, forearm up), slump, floor (lying on the floor), rush (running), reach, restrain, brace, point, cower.
// Local frame: floor at y 0 under `at`, +Z = forward (toward the nose), +X = left; heading 0 keeps local = world.
import * as THREE from 'three';
import { RectAreaLightUniformsLib } from 'three/addons/lights/RectAreaLightUniformsLib.js';
import { plain } from '../shared/materials.js';
import { yawFromHeading } from './common.js';
import { clamp, smooth, lerp } from '../shared/util.js';

const PI = Math.PI, DEG = PI / 180;
const CLAY = 0xEEEEEB, CLAY2 = 0xDCDCD8, CLAY3 = 0xC6C6C2, INK = 0x1E1F22, BLUE = 0x9DBAE6;
const ease = (u) => { u = clamp(u, 0, 1); return u * u * (3 - 2 * u); };

// ── small geometry helpers ───────────────────────────────────────────────────────────────────────────────────────
function rbox(w, h, d, r = 0.02, seg = 2) {
  const g = new THREE.BoxGeometry(w, h, d, seg * 2 + 1, seg * 2 + 1, seg * 2 + 1), p = g.attributes.position, v = new THREE.Vector3();
  r = Math.min(r, w / 2, h / 2, d / 2);
  const hx = w / 2 - r, hy = h / 2 - r, hz = d / 2 - r;
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i), y = p.getY(i), z = p.getZ(i), cx = clamp(x, -hx, hx), cy = clamp(y, -hy, hy), cz = clamp(z, -hz, hz);
    v.set(x - cx, y - cy, z - cz); const l = v.length(); if (l > 1e-6) v.multiplyScalar(r / l); p.setXYZ(i, cx + v.x, cy + v.y, cz + v.z);
  }
  g.computeVertexNormals(); return g;
}
const mk = (parent, g, m, x = 0, y = 0, z = 0, o = {}) => {
  const s = new THREE.Mesh(g, m); s.position.set(x, y, z);
  if (o.rx) s.rotation.x = o.rx; if (o.ry) s.rotation.y = o.ry; if (o.rz) s.rotation.z = o.rz;
  s.castShadow = o.cast ?? true; s.receiveShadow = true; parent.add(s); return s;
};
function mirrorX(geo) {
  geo.scale(-1, 1, 1);
  const flip = (a) => { if (!a) return; for (let i = 0; i < a.count; i += 3) for (let k = 0; k < a.itemSize; k++) { const t = a.array[(i + 1) * a.itemSize + k]; a.array[(i + 1) * a.itemSize + k] = a.array[(i + 2) * a.itemSize + k]; a.array[(i + 2) * a.itemSize + k] = t; } a.needsUpdate = true; };
  if (geo.index) { const ix = geo.index.array; for (let i = 0; i < ix.length; i += 3) { const t = ix[i + 1]; ix[i + 1] = ix[i + 2]; ix[i + 2] = t; } geo.index.needsUpdate = true; }
  else for (const n of Object.keys(geo.attributes)) flip(geo.attributes[n]);
  geo.computeVertexNormals(); return geo;
}
// a bright world all round a closed set: any gap between the panels reads as daylight, never as a black hole
function enclosure(parent, w, h, d, cz, color = 0xEEF2F6) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), new THREE.MeshBasicMaterial({ color, side: THREE.BackSide, fog: false }));
  m.position.set(0, h / 2 - 0.5, cz); m.castShadow = false; m.receiveShadow = false; m.name = 'enclosure'; m.userData.noQA = true; parent.add(m); return m;
}
function canvasTex(w, h, draw) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}
// a soft dark disc on the floor: the contact shading the clay needs to sit down (the engine draws none indoors)
let SOFT = null;
function softTex() {
  return (SOFT ||= canvasTex(128, 128, (x, w, h) => { const g = x.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, w / 2); g.addColorStop(0, 'rgba(0,0,0,0.55)'); g.addColorStop(0.55, 'rgba(0,0,0,0.22)'); g.addColorStop(1, 'rgba(0,0,0,0)'); x.fillStyle = g; x.fillRect(0, 0, w, h); }));
}
function contact(parent, x, z, w, d, y = 0.004, k = 1) {
  const m = new THREE.Mesh(new THREE.PlaneGeometry(w, d), new THREE.MeshBasicMaterial({ map: softTex(), transparent: true, depthWrite: false, opacity: 0.55 * k }));
  m.rotation.x = -PI / 2; m.position.set(x, y, z); m.name = 'contactShadow'; m.castShadow = false; m.receiveShadow = false; m.renderOrder = 1; parent.add(m); return m;
}
function mats() {
  return {
    clay: plain({ color: CLAY, roughness: 0.86, metalness: 0 }),
    clay2: plain({ color: CLAY2, roughness: 0.88, metalness: 0 }),
    clay3: plain({ color: CLAY3, roughness: 0.9, metalness: 0 }),
    ink: plain({ color: INK, roughness: 0.55, metalness: 0 }),
    seam: plain({ color: 0xA9A9A5, roughness: 0.9 }),
  };
}

// ── the mannequin: smooth clay, an egg head, capsule limbs; posed by joint angles ────────────────────────────────────
// angles (radians): spine [lean fwd, twist (+ = toward +X / left), side (+ = top toward -X / right)], head [nod down,
// turn (+ left), tilt], per side L / R: sh [flex fwd, abduct out], el (flex), hip (flex fwd), kn (flex)
const POSES = {
  stand:   { py: 0.95, sp: [0.02, 0, 0], hd: [0.05, 0, 0], L: { sh: [0.05, 0.1], el: 0.15, hip: 0, kn: 0.02 }, R: { sh: [0.05, 0.1], el: 0.15, hip: 0, kn: 0.02 } },
  sit:     { py: 0.52, pz: -0.02, sp: [-0.1, 0, 0], hd: [0.05, 0, 0], L: { sh: [0.35, 0.12], el: 1.0, hip: 1.52, kn: 1.42 }, R: { sh: [0.35, 0.12], el: 1.0, hip: 1.52, kn: 1.42 } },
  fly:     { py: 0.52, pz: -0.02, sp: [0.04, 0, 0], hd: [0.02, 0, 0], L: { sh: [0.95, 0.06], el: 0.62, hip: 1.5, kn: 1.3 }, R: { sh: [0.95, 0.06], el: 0.62, hip: 1.5, kn: 1.3 } },
  sit_turn:{ py: 0.52, pz: -0.02, sp: [-0.05, 0.5, 0], hd: [0.0, 0.7, 0], L: { sh: [0.3, 0.2], el: 0.9, hip: 1.52, kn: 1.42 }, R: { sh: [0.5, 0.1], el: 1.2, hip: 1.52, kn: 1.42 } },
  lunge:   { py: 0.78, pz: 0.12, sp: [0.62, 0.55, -0.32], hd: [0.0, 0.35, 0], dir: true,
             L: { sh: [1.55, 0.35], el: 0.25, hip: 1.0, kn: 1.1 }, R: { sh: [1.2, -0.05], el: 0.55, hip: 0.75, kn: 0.8 } },
  block:   { py: 0.54, pz: 0.02, sp: [0.28, -0.5, 0.3], hd: [-0.1, -0.55, 0.15], dir: true,
             L: { sh: [1.75, 0.55], el: 2.05, hip: 1.5, kn: 1.35 }, R: { sh: [0.9, 0.05], el: 0.6, hip: 1.45, kn: 1.3 } },
  slump:   { py: 0.5, pz: -0.02, sp: [0.72, 0, 0.28], hd: [0.75, 0.2, 0.35], L: { sh: [0.15, 0.1], el: 0.2, hip: 1.45, kn: 1.35 }, R: { sh: [0.25, 0.05], el: 0.25, hip: 1.45, kn: 1.4 } },
  floor:   { py: 0.13, lie: true, sp: [0, 0.05, 0], hd: [-0.15, 0.4, 0], L: { sh: [2.4, 0.5], el: 0.5, hip: 0.35, kn: 0.6 }, R: { sh: [0.4, 0.3], el: 0.3, hip: 0.1, kn: 0.15 } },
  rush:    { py: 0.9, sp: [0.38, 0, 0], hd: [-0.25, 0, 0], L: { sh: [0.7, 0.12], el: 1.3, hip: 0.6, kn: 0.6 }, R: { sh: [-0.5, 0.12], el: 1.2, hip: -0.25, kn: 0.9 } },
  reach:   { py: 0.93, sp: [0.3, 0.1, 0], hd: [-0.1, 0, 0], dir: true, L: { sh: [1.45, 0.15], el: 0.12, hip: 0.25, kn: 0.25 }, R: { sh: [0.4, 0.1], el: 0.6, hip: -0.05, kn: 0.15 } },
  restrain:{ py: 0.82, sp: [0.85, 0, 0], hd: [0.2, 0, 0], L: { sh: [1.25, 0.25], el: 0.5, hip: 0.75, kn: 0.7 }, R: { sh: [1.25, 0.25], el: 0.5, hip: 0.55, kn: 0.5 } },
  brace:   { py: 0.52, pz: 0.04, sp: [0.5, 0, 0], hd: [0.2, 0, 0], L: { sh: [1.15, 0.12], el: 0.55, hip: 1.45, kn: 1.2 }, R: { sh: [1.15, 0.12], el: 0.55, hip: 1.45, kn: 1.2 } },
  point:   { py: 0.95, sp: [0.05, 0.15, 0], hd: [0.0, 0.2, 0], dir: true, L: { sh: [1.6, 0.25], el: 0.0, hip: 0, kn: 0.02 }, R: { sh: [0.1, 0.1], el: 0.3, hip: 0, kn: 0.02 } },
  cower:   { py: 0.5, pz: 0.0, sp: [0.55, 0, 0], hd: [0.6, 0, 0], L: { sh: [1.9, 0.4], el: 2.0, hip: 1.55, kn: 1.5 }, R: { sh: [1.9, 0.4], el: 2.0, hip: 1.55, kn: 1.5 } },
};
POSES.idle = POSES.stand; POSES.seated = POSES.sit; POSES.lying = POSES.floor; POSES.run = POSES.rush;

function poseLerp(a, b, u) {
  const L = (x, y) => x + (y - x) * u, V = (x, y) => x.map((v, i) => L(v, y[i]));
  const side = (p, q) => ({ sh: V(p.sh, q.sh), el: L(p.el, q.el), hip: L(p.hip, q.hip), kn: L(p.kn, q.kn) });
  return { py: L(a.py, b.py), pz: L(a.pz || 0, b.pz || 0), lie: L(a.lie ? 1 : 0, b.lie ? 1 : 0), sp: V(a.sp, b.sp), hd: V(a.hd, b.hd), L: side(a.L, b.L), R: side(a.R, b.R) };
}
// a pose mirrored left/right (a lunge toward -X is the lunge toward +X seen in a mirror)
function mirror(p) {
  const q = JSON.parse(JSON.stringify(p));
  q.sp = [p.sp[0], -p.sp[1], -p.sp[2]]; q.hd = [p.hd[0], -p.hd[1], -p.hd[2]];
  q.L = { ...p.R, sh: [p.R.sh[0], p.R.sh[1]] }; q.R = { ...p.L, sh: [p.L.sh[0], p.L.sh[1]] };
  return q;
}

export function mannequin(color = 'white', o = {}) {
  const col = color === 'blue' ? BLUE : color === 'white' || color == null ? CLAY : new THREE.Color(color).getHex();
  const m = plain({ color: col, roughness: 0.8, metalness: 0 });
  const s = o.scale ?? 1;
  const root = new THREE.Group(); root.name = 'mannequin';
  const body = new THREE.Group(); root.add(body); body.scale.setScalar(s);
  const pelvis = new THREE.Group(); body.add(pelvis);
  mk(pelvis, new THREE.SphereGeometry(0.155, 20, 14).scale(1.0, 0.72, 0.78), m, 0, 0.0, 0);
  const spine = new THREE.Group(); spine.position.y = 0.06; pelvis.add(spine);
  mk(spine, new THREE.CapsuleGeometry(0.135, 0.24, 6, 16).scale(1.18, 1, 0.78), m, 0, 0.22, 0);       // waist + chest
  mk(spine, new THREE.SphereGeometry(0.17, 20, 14).scale(1.12, 0.62, 0.72), m, 0, 0.40, 0);          // shoulders
  const neck = new THREE.Group(); neck.position.y = 0.47; spine.add(neck);
  mk(neck, new THREE.CylinderGeometry(0.045, 0.055, 0.12, 12), m, 0, 0.05, 0);
  const head = new THREE.Group(); head.position.y = 0.1; neck.add(head);
  mk(head, new THREE.SphereGeometry(0.1, 28, 20).scale(0.92, 1.26, 1.04), m, 0, 0.115, 0.012);      // the egg
  const arm = (sx) => {
    const sh = new THREE.Group(); sh.position.set(sx * 0.205, 0.405, 0); spine.add(sh);
    mk(sh, new THREE.SphereGeometry(0.062, 16, 12), m, 0, -0.01, 0);
    mk(sh, new THREE.CapsuleGeometry(0.05, 0.22, 4, 12), m, 0, -0.14, 0);
    const el = new THREE.Group(); el.position.y = -0.285; sh.add(el);
    mk(el, new THREE.SphereGeometry(0.047, 14, 10), m, 0, 0, 0);
    mk(el, new THREE.CapsuleGeometry(0.041, 0.2, 4, 12), m, 0, -0.12, 0);
    mk(el, new THREE.SphereGeometry(0.048, 14, 10).scale(0.78, 1.25, 0.6), m, 0, -0.27, 0.0);       // the mitten hand
    return { sh, el };
  };
  const leg = (sx) => {
    const hip = new THREE.Group(); hip.position.set(sx * 0.092, -0.03, 0); pelvis.add(hip);
    mk(hip, new THREE.SphereGeometry(0.075, 16, 12), m, 0, 0, 0);
    mk(hip, new THREE.CapsuleGeometry(0.07, 0.3, 4, 14), m, 0, -0.2, 0);
    const kn = new THREE.Group(); kn.position.y = -0.42; hip.add(kn);
    mk(kn, new THREE.SphereGeometry(0.06, 14, 10), m, 0, 0, 0);
    mk(kn, new THREE.CapsuleGeometry(0.055, 0.31, 4, 12), m, 0, -0.2, 0);
    const an = new THREE.Group(); an.position.y = -0.42; kn.add(an);
    mk(an, rbox(0.095, 0.07, 0.24, 0.034), m, 0, -0.012, 0.055);
    return { hip, kn };
  };
  const J = { L: { ...arm(1), ...leg(1) }, R: { ...arm(-1), ...leg(-1) } };
  const sideSign = { L: 1, R: -1 };
  function apply(p, flip = 1) {
    const P = flip < 0 ? mirror(p) : p;
    const lie = P.lie || 0;
    pelvis.position.set(0, P.py * (1 - lie), P.pz || 0);
    body.position.set(0, P.py * lie, 0);
    body.rotation.set(-lie * PI / 2, 0, 0);
    spine.rotation.set(P.sp[0], P.sp[1], P.sp[2]);
    neck.rotation.set(P.hd[0] * 0.4, P.hd[1] * 0.4, P.hd[2] * 0.4);
    head.rotation.set(P.hd[0] * 0.6, P.hd[1] * 0.6, P.hd[2] * 0.6);
    for (const k of ['L', 'R']) {
      const j = J[k], q = P[k], sg = sideSign[k];
      j.sh.rotation.set(-q.sh[0], 0, sg * q.sh[1]);
      j.el.rotation.set(-q.el, 0, 0);
      j.hip.rotation.set(-q.hip, 0, sg * 0.03);
      j.kn.rotation.set(q.kn, 0, 0);
    }
  }
  // a run / walk cycle on top of a pose (phase in cycles)
  function gait(p, phase, amp = 1) {
    const s = Math.sin(phase * 2 * PI), c = Math.cos(phase * 2 * PI);
    const q = JSON.parse(JSON.stringify(p));
    q.L.hip = 0.25 + 0.75 * amp * s; q.R.hip = 0.25 - 0.75 * amp * s;
    q.L.kn = 0.35 + 0.8 * amp * Math.max(0, -c); q.R.kn = 0.35 + 0.8 * amp * Math.max(0, c);
    q.L.sh = [-0.65 * amp * s, 0.12]; q.R.sh = [0.65 * amp * s, 0.12];
    q.L.el = q.R.el = 1.25; q.py = p.py - 0.03 * Math.abs(c);
    return q;
  }
  return { root, apply, gait, mat: m };
}

// a person's timeline: poses eased over 0.7 s, an optional path walked / run from `start`
function personTimeline(spec) {
  const list = Array.isArray(spec.poses) && spec.poses.length ? spec.poses.slice().sort((a, b) => a.t - b.t) : [{ t: 0, pose: spec.pose || 'stand' }];
  const P = (n) => POSES[n] || POSES.stand;
  const dirFlip = (n) => (P(n).dir ? (spec.flip ?? 1) : 1);
  return (t) => {
    let i = 0; while (i + 1 < list.length && t >= list[i + 1].t) i++;
    const cur = list[i], prev = list[Math.max(0, i - 1)];
    const a = dirFlip(prev.pose) < 0 ? mirror(P(prev.pose)) : P(prev.pose), b = dirFlip(cur.pose) < 0 ? mirror(P(cur.pose)) : P(cur.pose);
    const u = i === 0 ? 1 : ease((t - cur.t) / (cur.ease ?? 0.7));
    return poseLerp(a, b, u);
  };
}
function pathFn(path, speed, start) {
  if (!Array.isArray(path) || path.length < 2) return null;
  const segs = []; let L = 0;
  for (let i = 1; i < path.length; i++) { const a = path[i - 1], b = path[i], l = Math.hypot(b[0] - a[0], b[1] - a[1]); segs.push({ a, b, l, s0: L }); L += l; }
  const v = speed || 3.2, t0 = start || 0, ramp = 0.45;
  const sAt = (t) => { const tt = t - t0; if (tt <= 0) return 0; const s = tt < ramp ? 0.5 * v * tt * tt / ramp : 0.5 * v * ramp + v * (tt - ramp); return Math.min(L, s); };
  return (t) => {
    const s = sAt(t); let g = segs[segs.length - 1];
    for (const q of segs) if (s <= q.s0 + q.l) { g = q; break; }
    const u = g.l > 0 ? (s - g.s0) / g.l : 1;
    return { x: lerp(g.a[0], g.b[0], u), z: lerp(g.a[1], g.b[1], u), yaw: Math.atan2(g.b[0] - g.a[0], g.b[1] - g.a[1]), s, moving: s > 0 && s < L - 0.01 };
  };
}
function addPeople(group, list, places, updates, colorOf) {
  for (const sp of list || []) {
    const pl = places(sp);
    if (!pl) continue;
    const M = mannequin(colorOf ? colorOf(sp) : (sp.color || 'white'), { scale: sp.scale });
    const holder = new THREE.Group(); holder.position.set(pl.x, pl.y || 0, pl.z); holder.rotation.y = pl.yaw ?? 0; group.add(holder); holder.add(M.root);
    const tl = personTimeline({ ...sp, flip: sp.flip ?? pl.flip });
    const path = pathFn(sp.path, sp.speed, sp.start);
    const shadow = contact(group, pl.x, pl.z, 0.9, 0.9, (pl.y || 0) + 0.004, 0.8);
    const st = { x: pl.x, z: pl.z };
    const up = (t) => {
      let p = tl(t);
      if (path) {
        const q = path(t);
        holder.position.set(q.x, pl.y || 0, q.z); if (q.s > 0) holder.rotation.y = q.yaw;
        if (q.moving) p = M.gait(POSES.rush, q.s / 1.6, 1);
        shadow.position.set(q.x, (pl.y || 0) + 0.004, q.z); st.x = q.x; st.z = q.z;
      }
      // a breath: the clay is never perfectly still
      p.sp = [p.sp[0] + 0.012 * Math.sin(t * 1.7 + pl.z), p.sp[1], p.sp[2]];
      M.apply(p);
    };
    up(0); updates.push(up);
  }
}

// ── canvas screens: the 737 MAX's 15-inch display units ─────────────────────────────────────────────────────────────
// the primary flight display at an altitude (ft), a pitch (deg, + nose up) and a speed (kt): the attitude ball, the speed
// and altitude tapes with their boxes, the vertical speed; drawn again whenever the altitude moves (live PFD)
function drawPFD(x, w, h, alt = 34000, pitch = 0, spd = 280, vs = 0) {
  x.fillStyle = '#05070A'; x.fillRect(0, 0, w, h);
  const cy = 186 + pitch * 5.5;
  x.save(); x.beginPath(); x.rect(120, 60, 270, 250); x.clip();
  x.fillStyle = '#3A86D8'; x.fillRect(100, cy - 400, 320, 400); x.fillStyle = '#8A5A2E'; x.fillRect(100, cy, 320, 400);
  x.strokeStyle = '#FFFFFF'; x.lineWidth = 3; x.beginPath(); x.moveTo(100, cy); x.lineTo(420, cy); x.stroke();
  x.lineWidth = 2; for (let k = -6; k <= 6; k++) if (k) { const y = cy - k * 27.5, l = k % 2 ? 26 : 52; x.beginPath(); x.moveTo(255 - l, y); x.lineTo(255 + l, y); x.stroke(); }
  x.restore();
  x.strokeStyle = '#FFD84A'; x.lineWidth = 6; x.beginPath(); x.moveTo(190, 186); x.lineTo(232, 186); x.moveTo(278, 186); x.lineTo(320, 186); x.stroke();
  x.fillStyle = '#2A2E36'; x.fillRect(30, 60, 70, 250); x.fillRect(404, 60, 84, 250);
  x.save(); x.beginPath(); x.rect(404, 60, 84, 250); x.clip();
  x.fillStyle = '#E8E8E8'; x.font = 'bold 19px monospace';
  const a0 = Math.floor(alt / 200) * 200;
  for (let k = -4; k <= 4; k++) { const v = a0 + k * 200, y = 192 - (v - alt) * 0.22; x.fillText(String(v), 412, y); x.fillRect(480, y - 6, 8, 2); }
  x.restore();
  x.save(); x.beginPath(); x.rect(30, 60, 70, 250); x.clip();
  x.fillStyle = '#E8E8E8'; const s0 = Math.floor(spd / 10) * 10;
  for (let k = -4; k <= 4; k++) { const v = s0 + k * 10, y = 192 - (v - spd) * 4.4; x.fillText(String(v), 42, y); }
  x.restore();
  x.fillStyle = '#000'; x.fillRect(26, 170, 78, 34); x.fillRect(400, 168, 92, 38); x.strokeStyle = '#FFF'; x.lineWidth = 2; x.strokeRect(26, 170, 78, 34); x.strokeRect(400, 168, 92, 38);
  x.fillStyle = '#FFF'; x.font = 'bold 22px monospace'; x.fillText(String(Math.round(spd)), 40, 195); x.fillText(String(Math.round(alt / 20) * 20).padStart(5, ' '), 406, 196);
  if (vs < -4000) { x.fillStyle = '#FF5A4A'; x.fillRect(470, 250, 10, 60); }
  x.fillStyle = '#2A2E36'; x.beginPath(); x.arc(255, 380, 95, PI, 2 * PI); x.fill();
  x.fillStyle = '#4ADE80'; x.font = 'bold 18px monospace'; x.fillText('LNAV   VNAV PTH   CMD', 140, 36);
}
let SCREENS = null;
function screens() {
  if (SCREENS) return SCREENS;
  const pfd = canvasTex(512, 384, (x, w, h) => drawPFD(x, w, h));
  const nd = canvasTex(512, 384, (x, w, h) => {
    x.fillStyle = '#04060A'; x.fillRect(0, 0, w, h);
    x.strokeStyle = '#E8E8E8'; x.lineWidth = 2; x.beginPath(); x.arc(256, 330, 250, PI * 1.15, PI * 1.85); x.stroke();
    for (let k = 0; k <= 12; k++) { const a = PI * 1.15 + k * (PI * 0.7 / 12); x.beginPath(); x.moveTo(256 + Math.cos(a) * 250, 330 + Math.sin(a) * 250); x.lineTo(256 + Math.cos(a) * 236, 330 + Math.sin(a) * 236); x.stroke(); }
    x.beginPath(); x.arc(256, 330, 125, PI * 1.15, PI * 1.85); x.setLineDash([6, 8]); x.stroke(); x.setLineDash([]);
    x.strokeStyle = '#E04DE0'; x.lineWidth = 4; x.beginPath(); x.moveTo(256, 330); x.lineTo(286, 170); x.lineTo(330, 40); x.stroke();
    x.fillStyle = '#E8E8E8'; x.beginPath(); x.moveTo(256, 312); x.lineTo(246, 340); x.lineTo(266, 340); x.closePath(); x.fill();
    x.fillStyle = '#4ADE80'; x.font = 'bold 18px monospace'; x.fillText('GS 482  TAS 470', 18, 30); x.fillStyle = '#E04DE0'; x.fillText('TLV', 300, 70);
  });
  const eng = canvasTex(512, 384, (x, w, h) => {
    x.fillStyle = '#04060A'; x.fillRect(0, 0, w, h);
    for (const cx of [150, 360]) {
      x.strokeStyle = '#E8E8E8'; x.lineWidth = 4; x.beginPath(); x.arc(cx, 140, 80, PI * 0.8, PI * 2.05); x.stroke();
      x.strokeStyle = '#4ADE80'; x.lineWidth = 5; x.beginPath(); x.moveTo(cx, 140); x.lineTo(cx + Math.cos(PI * 1.75) * 74, 140 + Math.sin(PI * 1.75) * 74); x.stroke();
      x.fillStyle = '#E8E8E8'; x.font = 'bold 24px monospace'; x.fillText('88.4', cx - 30, 210);
      x.strokeStyle = '#E8E8E8'; x.lineWidth = 3; x.beginPath(); x.arc(cx, 300, 52, PI * 0.8, PI * 2.05); x.stroke();
    }
    x.fillStyle = '#4ADE80'; x.font = 'bold 18px monospace'; x.fillText('N1', 240, 150); x.fillText('EGT', 236, 310);
  });
  for (const t of [pfd, nd, eng]) t.anisotropy = 8;
  return (SCREENS = { pfd, nd, eng });
}
let DOTS = null;
function dotsTex() {
  return (DOTS ||= (() => {
    const t = canvasTex(512, 512, (x, w, h) => {
      x.fillStyle = '#E4E4E1'; x.fillRect(0, 0, w, h);
      let s = 7; const r = () => ((s = (s * 16807) % 2147483647) / 2147483647);
      x.strokeStyle = '#C9C9C5'; x.lineWidth = 3; for (let k = 0; k <= 4; k++) { x.beginPath(); x.moveTo(0, k * 128); x.lineTo(w, k * 128); x.stroke(); x.beginPath(); x.moveTo(k * 128, 0); x.lineTo(k * 128, h); x.stroke(); }
      for (let k = 0; k < 520; k++) { x.fillStyle = r() < 0.12 ? '#6E6E6C' : '#9E9E9A'; const px = 10 + r() * (w - 20), py = 10 + r() * (h - 20); if (r() < 0.6) x.fillRect(px, py, 9, 4); else { x.beginPath(); x.arc(px, py, 3.2, 0, 2 * PI); x.fill(); } }
    });
    t.wrapS = t.wrapT = THREE.RepeatWrapping; return t;
  })());
}

// ── interior.flight_deck ────────────────────────────────────────────────────────────────────────────────────────────
const SEATS = { captain: { x: 0.56, z: 0 }, fo: { x: -0.56, z: 0 }, jump: { x: 0.0, z: -1.05 } };
function buildFlightDeck(item) {
  RectAreaLightUniformsLib.init();
  const M = mats(), g = new THREE.Group(); g.name = 'flight_deck';
  const updates = [], lights = [];
  const sky = new THREE.MeshBasicMaterial({ color: new THREE.Color(item.sky_color || 0xEAF1F8), toneMapped: true, fog: false });
  // floor + the walls (+X is the captain's side, the left)
  mk(g, rbox(2.9, 0.1, 3.6, 0.02), M.clay2, 0, -0.05, -0.1);
  mk(g, rbox(2.5, 0.012, 2.2, 0.004), M.clay3, 0, 0.006, -0.25, { cast: false });               // the floor mat
  for (const s of [1, -1]) {
    mk(g, rbox(0.12, 1.0, 3.0, 0.03), M.clay, s * 1.3, 0.5, -0.25);                                // lower sidewall up to the sill
    mk(g, rbox(0.42, 0.12, 1.9, 0.04), M.clay2, s * 1.07, 0.66, 0.1);                              // side console
    mk(g, rbox(0.14, 0.05, 0.42, 0.02), M.clay3, s * 1.0, 0.74, 0.45);                             // the tiller / armrest
    mk(g, rbox(0.1, 1.1, 1.5, 0.04), M.clay, s * 1.3, 1.17, -1.0, { rz: s * 0.16 });              // aft sidewall (circuit breakers)
    mk(g, new THREE.PlaneGeometry(1.2, 0.8), plain({ map: dotsTex(), roughness: 0.9 }), s * 1.215, 1.2, -1.0, { ry: -s * PI / 2, rz: 0, cast: false }).rotation.x = 0;
    // the side windows: three frames per side, sky behind
    const wins = [{ z: 0.25, w: 0.42 }, { z: 0.72, w: 0.4 }];
    for (const wv of wins) {
      mk(g, new THREE.PlaneGeometry(wv.w, 0.42), sky, s * 1.42, 1.22, wv.z, { ry: -s * PI / 2, cast: false });
    }
    mk(g, rbox(0.12, 0.12, 1.6, 0.04), M.clay, s * 1.3, 0.97, 0.45, { rz: s * 0.1 });             // sill
    mk(g, rbox(0.12, 0.14, 1.6, 0.04), M.clay, s * 1.22, 1.48, 0.45, { rz: s * 0.35 });            // header
    for (const z of [0.02, 0.48, 0.95]) mk(g, rbox(0.12, 0.62, 0.07, 0.025), M.clay, s * 1.3, 1.23, z, { rz: s * 0.16 });   // posts
  }
  for (const s of [1, -1]) {
    mk(g, rbox(0.1, 0.5, 0.3, 0.03), M.clay, s * 1.3, 1.22, -0.12, { rz: s * 0.16 });              // between the aft wall and the first window
    mk(g, rbox(0.1, 0.45, 2.6, 0.04), M.clay, s * 1.2, 1.76, -0.35, { rz: s * 0.5 });               // upper sidewall to the ceiling
    mk(g, new THREE.PlaneGeometry(0.36, 0.42), sky, s * 1.38, 1.24, 1.16, { ry: -s * PI / 2, cast: false });
    mk(g, rbox(0.12, 0.66, 0.08, 0.03), M.clay, s * 1.2, 1.24, 1.38, { rz: s * 0.2 });
  }
  mk(g, rbox(2.4, 0.66, 0.5, 0.04), M.clay2, 0, 0.88, 1.42);                                        // the nose under the windscreen
  mk(g, rbox(2.3, 0.06, 0.34, 0.02), M.clay, 0, 1.2, 1.46);                                         // the windscreen base
  enclosure(g, 6, 4, 8, -0.6);
  // the windscreen: two front panes and the centre post, sloping back; the nose structure under it
  for (const s of [1, -1]) mk(g, new THREE.PlaneGeometry(0.72, 0.5), sky, s * 0.4, 1.42, 1.45, { rx: -0.5, ry: PI, cast: false });
  mk(g, rbox(0.08, 0.6, 0.08, 0.03), M.clay, 0, 1.43, 1.36, { rx: -0.5 });                       // centre post
  for (const s of [1, -1]) mk(g, rbox(0.1, 0.62, 0.1, 0.035), M.clay, s * 0.81, 1.42, 1.3, { rx: -0.5, rz: s * 0.18 });
  mk(g, rbox(1.9, 0.12, 0.2, 0.05), M.clay, 0, 1.68, 1.22, { rx: -0.5 });                        // top frame
  mk(g, rbox(2.5, 0.14, 0.62, 0.05), M.clay, 0, 1.92, 0.78, { rx: 0.42 });                       // roof over the windscreen
  // the overhead panel: a sloping slab of switches between the seats
  const ovh = mk(g, rbox(1.0, 0.07, 1.25, 0.03), M.clay2, 0, 1.93, 0.05, { rx: 0.2 });
  mk(g, new THREE.PlaneGeometry(0.9, 1.15), plain({ map: dotsTex(), roughness: 0.85 }), 0, 1.894, 0.05, { rx: PI / 2 + 0.2, cast: false });
  for (const s of [1, -1]) mk(g, rbox(0.8, 0.08, 2.4, 0.04), M.clay, s * 0.92, 2.02, -0.35, { rz: -s * 0.3 });                    // ceiling coves
  mk(g, rbox(1.2, 0.06, 2.0, 0.03), M.clay, 0, 2.08, -0.8);
  // the main instrument panel, the glareshield, the MCP
  const panel = new THREE.Group(); panel.position.set(0, 0, 0.98); panel.rotation.x = -0.12; g.add(panel);
  mk(panel, rbox(2.3, 0.62, 0.16, 0.03), M.clay, 0, 0.84, 0);
  const S = screens();
  const du = (map, x, w = 0.33, h = 0.25) => {
    mk(panel, rbox(w + 0.05, h + 0.05, 0.03, 0.012), M.ink, x, 0.86, -0.085);
    mk(panel, new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map, toneMapped: true }), x, 0.86, -0.102, { ry: PI, cast: false });
  };
  // `pfd_alt` [{t, alt, pitch, spd}]: both PFDs live — the altitude tape unwinds on the keys
  const pk = Array.isArray(item.pfd_alt) ? item.pfd_alt.slice().sort((a, b) => a.t - b.t) : null;
  const pfdAt = (t, f, d) => { const ks = pk.filter((k) => k[f] !== undefined); if (!ks.length) return d; if (t <= ks[0].t) return ks[0][f]; for (let i = 1; i < ks.length; i++) if (t <= ks[i].t) return lerp(ks[i - 1][f], ks[i][f], ease((t - ks[i - 1].t) / Math.max(1e-3, ks[i].t - ks[i - 1].t))); return ks[ks.length - 1][f]; };
  let live = null;
  if (pk && pk.length) {
    const c = document.createElement('canvas'); c.width = 512; c.height = 384; const cx = c.getContext('2d');
    live = new THREE.CanvasTexture(c); live.colorSpace = THREE.SRGBColorSpace; live.anisotropy = 8;
    let last = '';
    updates.push((t) => {
      const alt = pfdAt(t, 'alt', 34000), pi = pfdAt(t, 'pitch', 0), sp = pfdAt(t, 'spd', 280);
      const dt = 0.1, vs = (pfdAt(t + dt, 'alt', alt) - pfdAt(Math.max(0, t - dt), 'alt', alt)) / (t > dt ? 2 * dt : dt) * 60;
      const key = `${Math.round(alt)}|${pi.toFixed(1)}|${Math.round(sp)}`;
      if (key !== last) { drawPFD(cx, 512, 384, alt, pi, sp, vs); live.needsUpdate = true; last = key; }
    });
  }
  du(live || S.pfd, 0.82); du(S.nd, 0.44); du(S.eng, 0.0); du(S.nd, -0.44); du(live || S.pfd, -0.82);
  for (const x of [1.04, -1.04]) mk(panel, rbox(0.12, 0.3, 0.05, 0.02), M.clay2, x, 0.83, -0.08);
  mk(g, rbox(2.34, 0.1, 0.62, 0.045), M.clay, 0, 1.17, 1.06);                                     // glareshield
  mk(g, rbox(1.3, 0.09, 0.05, 0.02), M.clay2, 0, 1.15, 0.745);                                    // MCP face
  for (let k = 0; k < 9; k++) mk(g, new THREE.CylinderGeometry(0.016, 0.016, 0.03, 12), M.ink, -0.56 + k * 0.14, 1.15, 0.715, { rx: PI / 2 });
  for (const s of [1, -1]) mk(g, rbox(0.3, 0.08, 0.05, 0.02), M.clay2, s * 0.86, 1.15, 0.745);   // EFIS panels
  mk(g, rbox(2.3, 0.55, 0.5, 0.04), M.clay2, 0, 0.27, 1.05);                                      // under the panel
  // the centre pedestal with the thrust levers, flap and speedbrake handles, the stab trim wheels
  const ped = new THREE.Group(); g.add(ped);
  mk(ped, rbox(0.52, 0.62, 1.15, 0.04), M.clay, 0, 0.31, 0.26);
  mk(ped, rbox(0.52, 0.2, 0.55, 0.04), M.clay, 0, 0.72, 0.7, { rx: -0.35 });
  mk(ped, new THREE.PlaneGeometry(0.46, 0.9), plain({ map: dotsTex(), roughness: 0.85 }), 0, 0.622, 0.12, { rx: -PI / 2, cast: false });
  for (const x of [0.07, -0.07]) {                                                                  // the two thrust levers
    mk(ped, rbox(0.035, 0.22, 0.035, 0.012), M.clay2, x, 0.83, 0.48, { rx: 0.25 });
    mk(ped, rbox(0.1, 0.05, 0.06, 0.02), M.clay, x, 0.94, 0.51);
  }
  mk(ped, rbox(0.03, 0.16, 0.03, 0.01), M.clay2, 0.2, 0.8, 0.5, { rx: 0.2 }); mk(ped, rbox(0.06, 0.05, 0.06, 0.02), M.clay, 0.2, 0.88, 0.52);   // speedbrake
  mk(ped, rbox(0.03, 0.16, 0.03, 0.01), M.clay2, -0.2, 0.8, 0.5, { rx: 0.2 }); mk(ped, rbox(0.07, 0.05, 0.05, 0.02), M.clay, -0.2, 0.88, 0.52);  // flaps
  for (const s of [1, -1]) {
    const wheel = mk(ped, new THREE.CylinderGeometry(0.15, 0.15, 0.06, 32), M.ink, s * 0.29, 0.52, 0.36, { rz: PI / 2 });
    mk(ped, rbox(0.012, 0.22, 0.03, 0.005), plain({ color: 0xF2F2F0, roughness: 0.6 }), s * 0.322, 0.52, 0.36);
    updates.push((t) => { wheel.rotation.x = (item.trim_spin ? t * 2.4 : 0); });
  }
  contact(g, 0, 0.3, 0.9, 1.6, 0.016, 0.9);
  // the pilot seats
  const seat = (sx, sz) => {
    const sg = new THREE.Group(); sg.position.set(sx, 0, sz); g.add(sg);
    mk(sg, rbox(0.12, 0.3, 0.42, 0.04), M.clay3, 0, 0.15, -0.05);                                    // the pedestal
    mk(sg, rbox(0.54, 0.12, 0.52, 0.05), M.clay, 0, 0.42, 0.0);                                       // pan
    mk(sg, rbox(0.52, 0.72, 0.13, 0.06), M.clay, 0, 0.84, -0.27, { rx: -0.14 });                      // back
    mk(sg, rbox(0.3, 0.2, 0.1, 0.05), M.clay, 0, 1.3, -0.33, { rx: -0.14 });                          // headrest
    for (const s of [1, -1]) mk(sg, rbox(0.07, 0.05, 0.36, 0.02), M.clay2, s * 0.3, 0.68, -0.02);     // armrests
    for (const s of [1, -1]) mk(sg, rbox(0.03, 0.22, 0.03, 0.01), M.clay2, s * 0.3, 0.57, -0.15);
    contact(g, sx, sz - 0.05, 0.9, 0.9, 0.016, 0.9);
    return sg;
  };
  seat(SEATS.captain.x, SEATS.captain.z); seat(SEATS.fo.x, SEATS.fo.z);
  // the control columns with their yokes, the rudder pedals
  for (const s of [1, -1]) {
    const x = s * 0.56, col = new THREE.Group(); col.position.set(x, 0, 0.62); g.add(col);
    mk(col, rbox(0.07, 0.62, 0.07, 0.03), M.clay3, 0, 0.31, 0, { rx: -0.12 });
    mk(col, rbox(0.38, 0.05, 0.05, 0.022), M.clay, 0, 0.66, -0.05);
    for (const k of [1, -1]) mk(col, rbox(0.05, 0.16, 0.055, 0.024), M.clay, k * 0.18, 0.72, -0.05, { rz: -k * 0.2 });
    mk(col, rbox(0.1, 0.07, 0.03, 0.012), M.clay2, 0, 0.66, -0.08);
    for (const k of [1, -1]) mk(g, rbox(0.1, 0.18, 0.03, 0.015), M.clay3, x + k * 0.12, 0.12, 0.88, { rx: -0.45 });
    updates.push((t) => { if (item.yoke_shake) col.rotation.x = 0.04 * Math.sin(t * 9.3) * smooth(clamp((t - (item.yoke_shake?.[0] ?? 0)) / 0.5, 0, 1)); });
  }
  // the aft wall with the flight-deck door (opens into the flight deck), a white vestibule behind it
  const zb = -1.62;
  mk(g, rbox(1.05, 2.2, 0.1, 0.03), M.clay, 0.88, 1.1, zb); mk(g, rbox(1.05, 2.2, 0.1, 0.03), M.clay, -0.88, 1.1, zb);
  mk(g, rbox(0.72, 0.28, 0.1, 0.03), M.clay, 0, 2.06, zb);
  const hinge = new THREE.Group(); hinge.position.set(0.33, 0, zb + 0.06); g.add(hinge);
  mk(hinge, rbox(0.66, 1.9, 0.07, 0.02), M.clay2, -0.33, 0.96, 0.0);
  mk(hinge, rbox(0.04, 0.16, 0.04, 0.015), M.ink, -0.6, 1.0, 0.05);
  mk(hinge, rbox(0.14, 0.08, 0.02, 0.01), M.ink, -0.33, 1.55, 0.04);                                // the viewer / keypad
  const doorAt = (t) => {
    const d = item.door;
    if (Array.isArray(d)) { let v = 0; for (const k of d) { if (t >= k.t) v = k.open ? 1 : 0; } const last = d.filter((k) => t >= k.t).pop(); if (!last) return 0; const u = ease((t - last.t) / 0.9); const prev = d[d.indexOf(last) - 1]; const p0 = prev ? (prev.open ? 1 : 0) : 0; return lerp(p0, v, u); }
    return d === 'open' || d === true ? 1 : 0;
  };
  updates.push((t) => { hinge.rotation.y = -doorAt(t) * 1.45; });
  mk(g, rbox(2.6, 0.1, 1.8, 0.02), M.clay2, 0, -0.05, zb - 0.95);
  mk(g, new THREE.PlaneGeometry(2.4, 2.3), new THREE.MeshBasicMaterial({ color: 0xF4F4F2, fog: false }), 0, 1.15, zb - 1.8, { cast: false });
  for (const s of [1, -1]) mk(g, rbox(0.1, 2.3, 1.8, 0.02), M.clay, s * 1.1, 1.15, zb - 0.95);
  mk(g, rbox(2.4, 0.1, 1.8, 0.02), M.clay, 0, 2.3, zb - 0.95);
  // light: the windscreen and side windows (area lights), a soft dome, a sun patch through the glass
  const day = item.light ?? 1;
  const front = new THREE.RectAreaLight(0xF2F6FB, 7.5 * day, 1.6, 0.6); front.position.set(0, 1.45, 1.25); front.lookAt(0, 0.9, -0.6); g.add(front); lights.push(front);
  for (const s of [1, -1]) { const sl = new THREE.RectAreaLight(0xF0F4FA, 4.5 * day, 1.0, 0.45); sl.position.set(s * 1.25, 1.22, 0.5); sl.lookAt(-s * 0.5, 0.8, 0.3); g.add(sl); lights.push(sl); }
  const dome = new THREE.PointLight(0xFFFBF4, 0.9 * day, 4.5, 2); dome.position.set(0, 1.85, -0.6); g.add(dome); lights.push(dome);
  const hemi = new THREE.HemisphereLight(0xFFFFFF, 0xB8B8B4, 0.55 * day); hemi.position.set(0, 10, 0); g.add(hemi); lights.push(hemi);
  const sun = new THREE.DirectionalLight(0xFFF6EA, 1.6 * day); sun.position.set(1.6, 3.2, 3.4); sun.target.position.set(-0.2, 0.4, -0.4);
  sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.02; sun.shadow.radius = 6;
  const sc = sun.shadow.camera; sc.left = -2.4; sc.right = 2.4; sc.top = 2.4; sc.bottom = -2.4; sc.near = 0.5; sc.far = 9;
  g.add(sun, sun.target); lights.push(sun);
  // the crew
  const places = (sp) => {
    if (sp.seat && SEATS[sp.seat]) { const s = SEATS[sp.seat]; return { x: s.x, z: s.z, yaw: 0, flip: sp.seat === 'fo' ? 1 : -1 }; }
    if (Array.isArray(sp.at)) return { x: sp.at[0], z: sp.at[1], yaw: (sp.heading ?? 0) * DEG, flip: sp.flip ?? 1 };
    return null;
  };
  addPeople(g, item.people || item.crew, places, updates);
  return { g, updates, lights, anchors: { captain: [0.56, 1.15, 0.0], fo: [-0.56, 1.15, 0.0], door: [0, 1.0, zb], panel: [0, 0.9, 0.95], pedestal: [0, 0.8, 0.4], windscreen: [0, 1.4, 1.4], eye: [0, 1.35, -1.25] } };
}

// ── interior.airliner_cabin ─────────────────────────────────────────────────────────────────────────────────────────
// rows run along -Z from the forward bulkhead (z = 0); row r (1-based) at z = -1.4 - (r - 1) * pitch; seats A-C on the
// left (+X), D-F on the right (-X); the aisle along x = 0
const SEAT_X = { A: 1.36, B: 0.9, C: 0.44, D: -0.44, E: -0.9, F: -1.36 };
function buildCabin(item) {
  RectAreaLightUniformsLib.init();
  const M = mats(), g = new THREE.Group(); g.name = 'airliner_cabin';
  const updates = [], lights = [];
  const rows = clamp(Math.round(item.rows ?? 16), 2, 32), pitch = 0.78, z0 = -1.4, zEnd = z0 - rows * pitch - 1.2;
  const L = -zEnd + 0.4, zc = (zEnd + 0.4) / 2;
  const sky = new THREE.MeshBasicMaterial({ color: 0xEDF3FA, fog: false });
  mk(g, rbox(3.7, 0.1, L, 0.02), M.clay2, 0, -0.05, zc);
  mk(g, rbox(0.52, 0.01, L - 0.6, 0.004), M.clay3, 0, 0.006, zc, { cast: false });                  // the aisle carpet
  // sidewalls with windows, the bins, the ceiling
  for (const s of [1, -1]) {
    mk(g, rbox(0.12, 0.75, L, 0.03), M.clay, s * 1.8, 0.37, zc);
    mk(g, rbox(0.12, 0.85, L, 0.04), M.clay, s * 1.72, 1.12, zc, { rz: s * 0.1 });
    for (let r = 0; r < rows + 1; r++) {
      const z = z0 - r * pitch + 0.1;
      mk(g, rbox(0.06, 0.32, 0.24, 0.1), M.clay3, s * 1.665, 1.12, z, { rz: s * 0.1 });
      mk(g, new THREE.PlaneGeometry(0.2, 0.28), sky, s * 1.64, 1.12, z, { ry: -s * PI / 2, cast: false });
    }
    const bins = mk(g, rbox(0.62, 0.42, L - 0.6, 0.08), M.clay2, s * 1.38, 1.83, zc + 0.1);
    for (let r = 0; r <= rows; r += 2) mk(g, rbox(0.62, 0.42, 0.012, 0.004), M.seam, s * 1.38, 1.83, z0 - r * pitch + 0.45, { cast: false });
    mk(g, rbox(0.6, 0.05, L - 0.6, 0.02), M.clay3, s * 1.36, 1.6, zc + 0.1);                       // passenger service units
    mk(g, rbox(0.7, 0.1, L, 0.04), M.clay, s * 0.85, 2.18, zc, { rz: -s * 0.22 });
  }
  mk(g, rbox(1.1, 0.08, L, 0.03), M.clay, 0, 2.28, zc);
  enclosure(g, 6, 4, L + 4, zc);
  mk(g, rbox(0.24, 0.02, L - 0.6, 0.01), new THREE.MeshBasicMaterial({ color: 0xFFFFFF }), 0, 2.235, zc + 0.1, { cast: false });   // light strip
  // the forward bulkhead: lavatory / galley walls and the flight-deck door in the middle
  const zf = 0.0;
  mk(g, rbox(1.25, 2.3, 0.12, 0.03), M.clay, 1.15, 1.15, zf); mk(g, rbox(1.25, 2.3, 0.12, 0.03), M.clay, -1.15, 1.15, zf);
  mk(g, rbox(0.95, 0.35, 0.12, 0.03), M.clay, 0, 2.12, zf);
  const hinge = new THREE.Group(); hinge.position.set(0.37, 0, zf - 0.02); g.add(hinge);
  mk(hinge, rbox(0.7, 1.92, 0.07, 0.02), M.clay2, -0.36, 0.97, 0);
  mk(hinge, rbox(0.04, 0.16, 0.04, 0.015), M.ink, -0.64, 1.0, -0.05);
  mk(hinge, rbox(0.12, 0.16, 0.02, 0.01), M.ink, -0.36, 1.32, -0.045);
  const open = (t) => { const d = item.door; if (Array.isArray(d)) { const last = d.filter((k) => t >= k.t).pop(); if (!last) return 0; const prev = d[d.indexOf(last) - 1]; return lerp(prev && prev.open ? 1 : 0, last.open ? 1 : 0, ease((t - last.t) / 0.8)); } return d === 'open' || d === true ? 1 : 0; };
  updates.push((t) => { hinge.rotation.y = open(t) * 1.5; });
  mk(g, new THREE.PlaneGeometry(0.72, 1.92), new THREE.MeshBasicMaterial({ color: 0xF7F8FA, fog: false }), 0, 0.97, zf + 0.9, { ry: PI, cast: false });   // the bright flight deck beyond
  mk(g, rbox(1.6, 0.1, 1.0, 0.02), M.clay2, 0, -0.05, 0.5);
  for (const s of [1, -1]) mk(g, rbox(0.1, 2.2, 1.0, 0.02), M.clay, s * 0.45, 1.1, 0.5);
  // the galley carts / lav doors on the bulkhead
  for (const s of [1, -1]) { mk(g, rbox(0.5, 1.6, 0.03, 0.01), M.clay2, s * 1.05, 0.95, zf - 0.075); mk(g, rbox(0.03, 0.14, 0.03, 0.01), M.ink, s * 0.84, 1.0, zf - 0.1); }
  // the seats: instanced pieces, a triple on each side of the aisle per row
  const parts = [
    { geo: rbox(0.44, 0.1, 0.46, 0.04), m: M.clay, y: 0.44, z: 0.0, rx: 0 },
    { geo: rbox(0.44, 0.66, 0.1, 0.05), m: M.clay, y: 0.86, z: -0.24, rx: -0.12 },
    { geo: rbox(0.3, 0.16, 0.1, 0.05), m: M.clay2, y: 1.22, z: -0.27, rx: -0.12 },
    { geo: rbox(0.05, 0.05, 0.4, 0.02), m: M.clay2, y: 0.64, z: -0.02, rx: 0, arm: true },
    { geo: rbox(0.36, 0.42, 0.02, 0.01), m: M.clay3, y: 0.86, z: -0.3, rx: -0.12, back: true },
    { geo: rbox(0.05, 0.4, 0.05, 0.015), m: M.clay3, y: 0.2, z: -0.05, rx: 0, leg: true },
  ];
  const seatsAt = [];
  for (let r = 1; r <= rows; r++) for (const c of 'ABCDEF') seatsAt.push({ r, c, x: SEAT_X[c], z: z0 - (r - 1) * pitch });
  const tmp = new THREE.Object3D();
  for (const p of parts) {
    const n = p.arm ? seatsAt.length + rows * 2 : seatsAt.length;
    const im = new THREE.InstancedMesh(p.geo, p.m, n); im.castShadow = true; im.receiveShadow = true; let k = 0;
    for (const st of seatsAt) {
      tmp.position.set(st.x + (p.arm ? 0.24 : 0), p.y, st.z + p.z); tmp.rotation.set(p.rx, 0, 0); tmp.updateMatrix(); im.setMatrixAt(k++, tmp.matrix);
    }
    if (p.arm) for (let r = 1; r <= rows; r++) for (const xx of [SEAT_X.C - 0.24, SEAT_X.F - 0.24]) { tmp.position.set(xx, p.y, z0 - (r - 1) * pitch + p.z); tmp.rotation.set(0, 0, 0); tmp.updateMatrix(); im.setMatrixAt(k++, tmp.matrix); }
    im.count = k; g.add(im);
  }
  for (let r = 1; r <= rows; r++) for (const s of [1, -1]) contact(g, s * 0.9, z0 - (r - 1) * pitch - 0.05, 1.6, 0.8, 0.016, 0.7);
  // passengers: `fill` of the seats (deterministic), the `highlight` seats pale blue, `people` placed by hand
  const fill = clamp(item.fill ?? 0.85, 0, 1), hl = new Set((item.highlight || []).map((x) => String(Array.isArray(x) ? x[0] + String(x[1]).toUpperCase() : x).toUpperCase()));
  const taken = new Set((item.people || []).filter((p) => p.row && p.seat).map((p) => p.row + String(p.seat).toUpperCase()));
  let sd = 1234567; const rnd = () => ((sd = (sd * 16807) % 2147483647) / 2147483647);
  const auto = [];
  for (const st of seatsAt) { const key = st.r + st.c; if (taken.has(key)) { rnd(); continue; } if (rnd() < fill) auto.push({ row: st.r, seat: st.c, pose: rnd() < 0.18 ? 'sit_turn' : 'sit', color: hl.has(key) ? 'blue' : 'white', flip: st.x > 0 ? -1 : 1 }); }
  const places = (sp) => {
    if (sp.row && sp.seat && SEAT_X[String(sp.seat).toUpperCase()] != null) return { x: SEAT_X[String(sp.seat).toUpperCase()], z: z0 - (sp.row - 1) * pitch, yaw: 0, flip: sp.flip };
    if (Array.isArray(sp.at)) return { x: sp.at[0], z: sp.at[1], yaw: (sp.heading ?? 0) * DEG, flip: sp.flip ?? 1 };
    return null;
  };
  addPeople(g, [...auto, ...(item.people || [])], places, updates, (sp) => (hl.has(String(sp.row) + String(sp.seat || '').toUpperCase()) ? 'blue' : (sp.color || 'white')));
  // light: the ceiling strip, the windows, a soft fill
  const day = item.light ?? 1;
  for (let k = 0; k < Math.ceil(L / 3); k++) { const zz = 0 - 1.5 - k * 3; if (zz < zEnd) break; const a = new THREE.RectAreaLight(0xFFFCF6, 5.5 * day, 0.3, 2.8); a.position.set(0, 2.2, zz); a.rotation.set(-PI / 2, 0, 0); g.add(a); lights.push(a); }
  for (const s of [1, -1]) { const w = new THREE.RectAreaLight(0xF0F5FC, 2.2 * day, L - 1, 0.4); w.position.set(s * 1.6, 1.15, zc); w.lookAt(-s * 2, 0.9, zc); g.add(w); lights.push(w); }
  const hemi = new THREE.HemisphereLight(0xFFFFFF, 0xBDBDB8, 0.6 * day); hemi.position.set(0, 10, 0); g.add(hemi); lights.push(hemi);
  const sun = new THREE.DirectionalLight(0xFFF4E6, 1.2 * day); sun.position.set(-6, 5, -3); sun.target.position.set(0, 0.6, -3);
  sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.02; sun.shadow.radius = 5;
  const sc = sun.shadow.camera; sc.left = -9; sc.right = 9; sc.top = 6; sc.bottom = -6; sc.near = 0.5; sc.far = 20;
  g.add(sun, sun.target); lights.push(sun);
  return { g, updates, lights, anchors: { door: [0, 1.0, 0], aisle: [0, 1.2, z0 - rows * pitch * 0.5], row1: [0, 1.0, z0], back: [0, 1.3, zEnd + 0.6] } };
}

// ── aircraft.b737: the exterior in white clay ───────────────────────────────────────────────────────────────────────
function buildB737(item) {
  const g = new THREE.Group(); g.name = 'b737';
  const body = new THREE.Group(); g.add(body);
  const skin = plain({ color: item.color != null ? new THREE.Color(item.color).getHex() : 0xF3F3F0, roughness: 0.86, metalness: 0.0, envMapIntensity: 0.5 });
  const skin2 = plain({ color: 0xE2E2DE, roughness: 0.7 }), dark = plain({ color: 0x2A2C30, roughness: 0.4 }), win = plain({ color: 0x3A4048, roughness: 0.25, metalness: 0.1 });
  const len = 39.5, R0 = 1.88;
  // the fuselage: a lathe with the 737's blunt nose and the long tail cone
  const pts = [], n = 64;
  for (let i = 0; i <= n; i++) {
    const t = i / n, z = lerp(len / 2, -len / 2, t);
    let k;
    if (t < 0.11) { const u = t / 0.11; k = Math.pow(Math.sin(u * PI / 2), 0.62); }
    else if (t > 0.78) { const u = (t - 0.78) / 0.22; k = lerp(1, 0.16, Math.pow(u, 1.35)); }
    else k = 1;
    pts.push(new THREE.Vector2(Math.max(0.02, R0 * k), z));
  }
  const fus = new THREE.LatheGeometry(pts, 48); fus.rotateX(PI / 2);       // the lathe axis along z, the nose at +z
  { const p = fus.attributes.position;
    for (let i = 0; i < p.count; i++) {
      const z = p.getZ(i), t = (len / 2 - z) / len;
      let dy = 0;
      if (t > 0.78) { const u = (t - 0.78) / 0.22, k = lerp(1, 0.16, Math.pow(u, 1.35)); dy = 0.84 * R0 * (1 - k); }
      else if (t < 0.11) { const u = t / 0.11, k = Math.pow(Math.sin(u * PI / 2), 0.62); dy = -0.22 * R0 * (1 - k); }
      p.setY(i, p.getY(i) * 1.04 + dy);
    }
    fus.computeVertexNormals(); }
  mk(body, fus, skin, 0, 0, 0);
  // flight-deck windows: six dark panes around the nose
  const nz = len / 2 - 2.35;
  for (const s of [1, -1]) {
    mk(body, rbox(0.62, 0.36, 0.05, 0.05), win, s * 0.42, 0.98, nz + 0.95, { rx: -0.62, ry: s * 0.16 });
    mk(body, rbox(0.05, 0.34, 0.52, 0.05), win, s * 1.36, 0.92, nz + 0.35, { rz: s * 0.48, ry: s * 0.12 });
    mk(body, rbox(0.05, 0.3, 0.42, 0.05), win, s * 1.6, 0.8, nz - 0.25, { rz: s * 0.38 });
  }
  // cabin windows and doors
  const wins = new THREE.InstancedMesh(rbox(0.05, 0.3, 0.22, 0.1), win, 2 * 32), tmp = new THREE.Object3D(); let k = 0;
  for (const s of [1, -1]) for (let i = 0; i < 32; i++) { const z = len / 2 - 6.4 - i * 0.78; if (Math.abs(z - (len / 2 - 17.6)) < 0.5) continue; tmp.position.set(s * (R0 * 1.0 - 0.005), 0.42, z); tmp.rotation.set(0, 0, s * 0.18); tmp.updateMatrix(); wins.setMatrixAt(k++, tmp.matrix); }
  wins.count = k; wins.castShadow = false; body.add(wins);
  for (const s of [1, -1]) for (const z of [len / 2 - 4.6, -len / 2 + 7.2]) mk(body, rbox(0.03, 1.8, 0.82, 0.12), skin2, s * (R0 + 0.005), 0.15, z, { cast: false });
  // wings: 25-degree sweep, dihedral, the split-tip winglets
  const wingGeo = (span, root, tip, sweep, thick) => {
    const sh = new THREE.Shape(); sh.moveTo(0, 0); sh.lineTo(span, -sweep); sh.lineTo(span, -sweep - tip); sh.lineTo(0, -root); sh.lineTo(0, 0);
    const geo = new THREE.ExtrudeGeometry(sh, { depth: thick, bevelEnabled: true, bevelThickness: thick * 0.45, bevelSize: Math.min(0.12, tip * 0.18), bevelSegments: 3, steps: 1 });
    geo.translate(0, 0, -thick / 2); geo.rotateX(PI / 2); return geo;        // span along +x, chord along -z (in the shape's y), thickness along y
  };
  const wz = 1.6;
  for (const s of [1, -1]) {
    const wg = new THREE.Group(); wg.position.set(s * 1.2, -0.92, wz); wg.rotation.z = s * 6 * DEG; body.add(wg);
    const geo = wingGeo(15.6, 6.4, 1.45, 7.3, 0.34); if (s < 0) mirrorX(geo);
    mk(wg, geo, skin, 0, 0, 0);
    // flap-track fairings under the wing
    for (const f of [0.3, 0.55, 0.78]) mk(wg, rbox(0.22, 0.24, 1.9, 0.1), skin2, s * 15.6 * f, -0.16, -(7.3 * f) - 4.6 * (1 - f) - 0.9);
    // the split-tip winglet (AT): up and a smaller one down
    const tipX = s * 15.65, tipZ = -7.3 - 0.7;
    mk(wg, rbox(0.12, 2.6, 1.15, 0.06), skin, tipX + s * 0.25, 1.25, tipZ - 0.15, { rz: -s * 0.2, rx: -0.38 });
    mk(wg, rbox(0.11, 1.05, 0.8, 0.05), skin, tipX + s * 0.2, -0.5, tipZ - 0.05, { rz: s * 0.35, rx: 0.3 });
    // the LEAP-1B nacelle: pylon, the cowl, the intake lip, the chevron exhaust
    const ex = s * 4.95, ez = 3.05;
    const nac = new THREE.Group(); nac.position.set(ex - s * 1.2, -0.95, ez - wz); wg.add(nac);
    mk(nac, rbox(0.32, 0.9, 3.4, 0.12), skin, 0, 0.55, -1.4);
    const cowl = new THREE.LatheGeometry([new THREE.Vector2(0.92, 1.85), new THREE.Vector2(1.04, 1.55), new THREE.Vector2(1.08, 0.6), new THREE.Vector2(1.0, -0.8), new THREE.Vector2(0.78, -1.75)], 40);
    cowl.rotateX(PI / 2); mk(nac, cowl, skin, 0, -0.6, 0);
    mk(nac, new THREE.TorusGeometry(0.93, 0.08, 12, 40), skin2, 0, -0.6, 1.85);
    mk(nac, new THREE.CircleGeometry(0.9, 40), dark, 0, -0.6, 1.8, { cast: false });
    mk(nac, new THREE.ConeGeometry(0.28, 0.5, 24).rotateX(PI / 2), skin2, 0, -0.6, 1.78);
    for (let c = 0; c < 14; c++) { const a = c / 14 * 2 * PI; mk(nac, new THREE.ConeGeometry(0.1, 0.24, 3).rotateX(-PI / 2), skin, Math.cos(a) * 0.74, -0.6 + Math.sin(a) * 0.74, -1.86, { cast: false }); }
    mk(nac, new THREE.CylinderGeometry(0.42, 0.24, 1.0, 24).rotateX(PI / 2), skin2, 0, -0.6, -2.2);
  }
  mk(body, rbox(2.9, 0.9, 7.2, 0.4), skin, 0, -1.25, 1.2);                                          // the wing-to-body fairing
  // the tail: the fin with its dorsal fillet, the tailplane
  const fin = new THREE.Shape(); fin.moveTo(0, 0); fin.lineTo(-6.2, 0); fin.lineTo(-8.9, 7.4); fin.lineTo(-7.0, 7.4); fin.lineTo(-1.0, 0.9); fin.lineTo(1.6, 0.25); fin.lineTo(0, 0);
  const fg = new THREE.ExtrudeGeometry(fin, { depth: 0.3, bevelEnabled: true, bevelThickness: 0.1, bevelSize: 0.1, bevelSegments: 2 }); fg.translate(0, 0, -0.15); fg.rotateY(-PI / 2);
  mk(body, fg, skin, 0, 1.15, -len / 2 + 9.6);
  for (const s of [1, -1]) {
    const tg = new THREE.Group(); tg.position.set(s * 0.6, 0.85, -len / 2 + 4.6); tg.rotation.z = s * 7 * DEG; body.add(tg);
    const geo = wingGeo(6.4, 3.6, 1.3, 3.3, 0.18); if (s < 0) mirrorX(geo); mk(tg, geo, skin, 0, 0, 0);
  }
  mk(body, new THREE.CylinderGeometry(0.16, 0.22, 0.6, 16).rotateX(PI / 2), dark, 0, 0.62, -len / 2 + 0.05);   // APU exhaust
  // the motion: along heading at speed, the altitude and attitude from the keys
  const keys = (Array.isArray(item.keys) ? item.keys : []).slice().sort((a, b) => a.t - b.t);
  const val = (f, t, d) => { const ks = keys.filter((x) => x[f] !== undefined); if (!ks.length) return d; if (t <= ks[0].t) return ks[0][f]; for (let i = 1; i < ks.length; i++) if (t <= ks[i].t) { const u = ease((t - ks[i - 1].t) / Math.max(1e-3, ks[i].t - ks[i - 1].t)); return lerp(ks[i - 1][f], ks[i][f], u); } return ks[ks.length - 1][f]; };
  return { g, body, val, len };
}

// ── catalog + build ─────────────────────────────────────────────────────────────────────────────────────────────────
const PEOPLE_DOC = 'people: [{seat: captain|fo|jump (flight deck) | row: n + seat: A-F (cabin) | at: [x, z] + heading, pose, poses: [{t, pose}] (eased 0.7 s), color: white|blue, flip: 1|-1 (mirrors a directed pose: lunge / block / reach / point toward the other side), path: [[x, z], ...] + speed + start (runs it)}] — poses: stand, sit, fly (hands on the yoke), sit_turn, lunge, block, slump, floor, rush, reach, restrain, brace, point, cower. The mannequins are smooth white clay with featureless egg heads; blue = the person the line is about';
export const CATALOG = {
  'aircraft.b737': {
    desc: 'BOEING 737 MAX 8 in white clay (39.5 m, 35.9 m span): the 737 nose with its six flight-deck windows, cabin windows, 25-degree swept wings with the split-tip AT winglets, CFM LEAP-1B nacelles with chevron exhausts, the fin with its dorsal fillet, no livery. Flies along `heading` at `speed` (default 230 m/s) at `alt` m; `keys` [{t, alt, pitch, roll}] ease the altitude (m), the nose (deg, - = nose down) and the bank: a dive is alt falling on the keys with pitch -10..-25. Anchors: body, nose, cockpit, tail, wing_l, wing_r, engine_l, engine_r. Film it with camera move chase (target objects:N, offset [side, up, back]) or keys around a slow / idle plane.',
    actions: ['idle', 'fly'], params: { at: '[x, z]', heading: 'deg', action: 'idle|fly', speed: 'm/s (230)', alt: 'm (10360 = 34,000 ft)', keys: '[{t, alt, pitch, roll}]', color: 'hex (white clay)' },
    footprint: [35.9, 39.5], height: 12.5, snap: false, fly: true, tags: ['aircraft', 'airliner', 'boeing', '737', 'b737', '737 max', 'jet', 'modern', 'flydubai', 'reconstruction'],
  },
  'interior.flight_deck': {
    desc: 'the BOEING 737 FLIGHT DECK in white clay (the reconstruction look): glareshield with the MCP, five display units (PFD / ND / engines, lit), the overhead panel, the centre pedestal with the two thrust levers and the black stab trim wheels, two pilot seats (captain left = +x 0.56, first officer right = -x 0.56, seat z 0, facing +z), control columns with yokes, side consoles, six windows full of bright sky, and the flight-deck door behind the seats (z -1.62; door closed|open or [{t, open}] — it swings into the flight deck). Floor y 0. Cameras: between the seats looking forward at eye height (pos [0, 1.35, -1.2], look [0, 1.05, 1.2]), over a pilot\'s shoulder (pos [0.9, 1.45, -0.6]), from the windscreen looking back at both faces (pos [0, 1.3, 1.05], look [0, 1.0, -0.6]), low by the pedestal. ' + PEOPLE_DOC + '. Anchors: captain, fo, door, panel, pedestal, windscreen, eye.',
    params: { at: '[x, z]', heading: 'deg', door: 'closed|open|[{t, open}]', people: 'list (see desc)', light: '0..1.5 daylight', yoke_shake: '[t0] the columns shake from t0 (stall / dive)', trim_spin: 'true: the trim wheels spin', pfd_alt: '[{t, alt (ft), pitch (deg), spd (kt)}]: both primary flight displays live — the altitude tape unwinds on the keys (a dive: 34000 -> 20000), red vertical speed when steep. Close-up on the captain\'s PFD: pos [0.6, 1.1, 0.42], look [0.82, 0.86, 0.88], fov 38' },
    footprint: [3.0, 5.4], height: 2.4, tags: ['interior', 'cockpit', 'flight deck', 'airliner', 'boeing', '737', 'modern', 'pilot', 'reconstruction'],
  },
  'interior.airliner_cabin': {
    desc: 'the ECONOMY CABIN of a single-aisle airliner (Boeing 737 / A320) in white clay: 3-3 seats at a 30-inch pitch (rows from z -1.4 backward, 0.78 m apart; seats A-C left at +x, D-F right at -x, the aisle at x 0), overhead bins, windows of bright sky, a ceiling light strip, the forward bulkhead at z 0 with the FLIGHT-DECK DOOR in the middle (door closed|open|[{t, open}]; the bright flight deck beyond). Passengers fill the seats (fill 0..1, deterministic), highlight ["12C", ...] tints those pale blue. Cameras: down the aisle from the back toward the door (pos [0, 1.45, zBack], look [0, 1.1, 0]), from the door looking back over the rows, low in the aisle, over a seat back. ' + PEOPLE_DOC + '. Anchors: door, aisle, row1, back.',
    params: { at: '[x, z]', heading: 'deg', rows: '2..32 (16)', fill: '0..1 (0.85)', highlight: '["12C", ...] seats in pale blue', door: 'closed|open|[{t, open}]', people: 'list (see desc)', light: '0..1.5' },
    footprint: [3.8, 16], height: 2.4, tags: ['interior', 'cabin', 'airliner', 'passengers', 'aisle', 'boeing', '737', 'modern', 'reconstruction'],
  },
};

export async function build(kind, item, ctx) {
  const at = Array.isArray(item.at) ? item.at : [0, 0];
  if (kind === 'aircraft.b737') {
    const P = buildB737(item);
    const root = new THREE.Group(); root.name = 'b737'; root.add(P.g);
    const head = (item.heading ?? 0) * DEG, yaw = yawFromHeading(item.heading ?? 0);
    const speed = item.action === 'idle' ? 0 : (item.speed ?? 230), alt0 = item.alt ?? item.altitude ?? 10360;
    const dir = new THREE.Vector3(Math.sin(yaw), 0, Math.cos(yaw));
    const anchors = {};
    const anchor = (name, x, y, z) => { const o = new THREE.Object3D(); o.position.set(x, y, z); o.name = name; P.body.add(o); anchors[name] = o; };
    anchor('nose', 0, 0.2, P.len / 2); anchor('cockpit', 0, 0.9, P.len / 2 - 2.0); anchor('tail', 0, 4.5, -P.len / 2 + 3); anchor('wing_l', 15, -0.4, -4); anchor('wing_r', -15, -0.4, -4); anchor('engine_l', 4.9, -1.6, 3); anchor('engine_r', -4.9, -1.6, 3);
    anchors.body = P.body;
    // distance flown is the integral of the speed projected on the ground (a dive keeps its airspeed)
    const update = (t) => {
      const alt = P.val('alt', t, alt0), pitch = P.val('pitch', t, 0) * DEG, roll = P.val('roll', t, 0) * DEG;
      const d = speed * t;
      root.position.set(at[0] + dir.x * d, alt, at[1] + dir.z * d);
      root.rotation.set(0, 0, 0); root.rotateY(yaw); root.rotateX(-pitch); root.rotateZ(roll);
    };
    update(0);
    return { root, radius: 22, height: 12.5, update, anchors, snapped: true, fly: true };
  }
  const B = kind === 'interior.flight_deck' ? buildFlightDeck(item) : buildCabin(item);
  const root = new THREE.Group(); root.name = kind; root.add(B.g);
  root.position.set(at[0], Array.isArray(item.pos) ? item.pos[1] : 0, at[1]); root.rotation.y = yawFromHeading(item.heading ?? 0) - PI;
  if ((item.heading ?? 0) === 0) root.rotation.y = 0;                     // heading 0 keeps local = world (rooms.js)
  root.userData.noQA = true;                                              // a closed set: the director's lens lives inside it
  const anchors = {};
  for (const [k, v] of Object.entries(B.anchors)) { const o = new THREE.Object3D(); o.position.set(v[0], v[1], v[2]); o.name = k; B.g.add(o); anchors[k] = o; }
  anchors.center = anchors.door;
  return { root, radius: 6, height: 2.4, update: (t) => { for (const u of B.updates) u(t); }, anchors, snapped: true };
}
