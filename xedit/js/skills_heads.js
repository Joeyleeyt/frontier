// xedit/js/skills_heads.js — pack "heads" (2026-10-15, session "Twitter edit recreation"): the creative-head moves of
// createwadnan r03 (2035946279646470179) beyond the 1:1 r03 skills that live in skills_intel_a.js.
//   photo_vanish   a person dissolves out of a print that is already on screen (the vanishing commissar), with an optional
//                  red marker loop drawn around his face first that stays around the empty spot.
// The poster's "symbolic head" (horns for SHAYTAN, a crown, puppet strings…) is an ASSET, not a skill: xedit/heads.py makes
// it (an AI edit of the real portrait, rules in its docstring) and giant_word_poster / manila_folder_dossier show it as their
// portrait. Needs pack intel_a (snap / marker_circle_face); load order does not matter — XC.intel is read at expand time.
(function () {
'use strict';
const SK = XC.SKILL, U = XC.U, PRE_IDS = new Set(Object.keys(XC.SKILL)), MINE = new Set();
const { fin } = U;
const DEG = Math.PI / 180;
const clone = o => JSON.parse(JSON.stringify(o === undefined ? null : o));
const snap = t => (XC.intel && XC.intel.snap ? XC.intel.snap(t) : t);
const poseFps = () => (XC.intel && XC.intel.CW && XC.intel.CW.step[0] ? XC.intel.CW.step[0].fps : 15);

// a point given in fractions of a polaroid's PRINT (the picture inside the white border, as GEN.ix_polaroid lays it out:
// side = side·w, top = side, bottom = bottom·h) → world px, rotated with the card
function printPoint(T, u, v) {
  const w = +T.w, h = +T.h, side = fin(T.side, 0.055) * w, top = side, bot = fin(T.bottom, 0.18) * h;
  const lx = -w / 2 + side + u * (w - 2 * side), ly = -h / 2 + top + v * (h - top - bot), a = fin(T.rot, 0) * DEG;
  return { x: +T.x + lx * Math.cos(a) - ly * Math.sin(a), y: +T.y + lx * Math.sin(a) + ly * Math.cos(a), pw: w - 2 * side, ph: h - top - bot };
}

SK.photo_vanish = {
  family: 'photo', dur: 0.6667, inputs: ['layer:polaroid', 'photo:retouched'],
  doc: 'The vanishing commissar: a person dissolves out of a print already on screen (an evidence-board polaroid, a dossier photo). The same card is redrawn with the retouched print and fades in over the original, so only the erased figure changes (the retouched print must have the original\'s framing — align it, and keep the original\'s pixels outside the erased figure). Optional: a red marker loop is drawn around his face first and stays around the empty water after he is gone. For people a regime erased (Yezhov, Trotsky, Jang Song-thaek), the purged, the disappeared. Use the REAL retouched print when one exists; an AI "remove the person" edit only illustrates a documented erasure and is never presented as the doctored original.',
  params: { target: 'board_ph1', src: 'photo_gone', dur: 0.6667, ease: 'inOutSine', circle: null, circle_t: null, circle_draw: 0.3333, circle_tilt: -6, circle_px: 4.5,
    color: '#E0162B', order_dz: 0.005, sound: 'reverse', end: null },
  example: { skill: 'photo_vanish', t: 1.8667, target: 'board_ph1', src: 'photo_gone', circle: { u: 0.705, v: 0.665, rx: 0.088, ry: 0.15 }, circle_t: 1.3333 },
  expand(n, E) {
    const T = E.find(n.target).filter(L => L.id === n.target)[0];
    if (!T || !E.img(n.src)) return {};
    const t0 = snap(n.t), out = n.end != null ? +n.end : T.out, L = [], sfx = [];
    L.push({ id: n.id, kind: T.kind, gen: T.gen, src: n.src, crop: T.crop, focus: T.focus, w: T.w, h: T.h, x: T.x, y: T.y, rot: T.rot, z: T.z, dof: T.dof,
      gradeCss: T.gradeCss, side: T.side, top: T.top, bottom: T.bottom, paper: T.paper, tint: T.tint, tint_alpha: T.tint_alpha, noise: T.noise,
      in: t0 - 0.001, out, order: fin(T.order, 10) + n.order_dz, tags: ['card', 'polaroid', 'vanish'],
      keys: { op: [[t0 - 0.001, 0, 'hold'], [t0, 0], [t0 + n.dur, 1, n.ease]] } });
    if (n.sound) sfx.push({ t: +(t0 - 0.05).toFixed(3), sound: n.sound, db: -18 });
    if (n.circle && SK.marker_circle_face) {
      const c = n.circle, p = printPoint(T, fin(c.u, 0.5), fin(c.v, 0.5)), tc = n.circle_t != null ? +n.circle_t : t0 - 0.5333;
      const mc = SK.marker_circle_face.expand(Object.assign(clone(SK.marker_circle_face.params), { id: n.id + '_ring', t: tc, x: p.x, y: p.y,
        rx: fin(c.rx, 0.09) * p.pw, ry: fin(c.ry, 0.15) * p.ph, tilt: n.circle_tilt, px: n.circle_px, color: n.color, draw: n.circle_draw,
        order: fin(T.order, 10) + n.order_dz + 0.002, end: out }), E);
      for (const l of mc.layers || []) L.push(l);
      sfx.push(...(mc.sfx || []));
    }
    return { layers: L, sfx };
  },
};

for (const id of Object.keys(SK)) if (!PRE_IDS.has(id)) MINE.add(id);
XC.heads = { MINE, printPoint, version: '1.0', fps: poseFps };
})();
