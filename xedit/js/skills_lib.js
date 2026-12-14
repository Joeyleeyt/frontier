// xedit/js/skills_lib.js — the XEDIT template LIBRARY's tiny adapters (xedit/library/*.json + expand.py). No per-video
// code lives here: a library template is pure data that maps slots onto the skills of the other packs; this file only
// holds what a slot cannot express with existing skills.
//  • S.lib_fonts = [{family, src (data URI), weight, style}] → registered as FontFaces before build() (kits.py waits for
//    every face in document.fonts): the brand fonts that kit.json does not ship (Caveat, a client's display face …).
//  • lib_* skills: small adapters named in the templates that use them (see library/README.md "adapters").
// Bundle position: expand.py puts "lib" after the other packs and before "showcase" (the adapters look the skills they wrap
// up when they EXPAND, so the order does not matter for them).
(function () {
'use strict';
const SK = XC.SKILL, U = XC.U, fin = U.fin, mix = U.mix, cl = U.cl;
const clone = o => JSON.parse(JSON.stringify(o || {}));

(function libFonts() {
  try {
    if (typeof S === 'undefined' || !S || !Array.isArray(S.lib_fonts) || typeof FontFace === 'undefined') return;
    for (const f of S.lib_fonts) {
      const ff = new FontFace(f.family, `url(${f.src})`, { weight: String(f.weight || '100 900'), style: f.style || 'normal' });
      document.fonts.add(ff); ff.load().catch(() => null);
    }
  } catch (e) { /* a missing face falls back to the next family of the stack */ }
})();

// ── lib_photo_cascade: sc_photo_cascade for PLAIN photographs ─────────────────────────────────────────────────────
// sc_photo_cascade slams pre-baked torn cards (PNG with alpha) onto paper; a plain photo would be a bare rectangle. This
// wraps it: every opaque photo card gets a warm paper border (the engine's photo-card border), an optional grade, and the
// same hard shadow / scale 1.35 → 1 / click on its beat. Cards that already have alpha keep their torn edge.
SK.lib_photo_cascade = {
  family: 'collage', dur: 4, inputs: ['photos (any real photograph)', 'a landing time per card'],
  doc: 'Archival photos land as bordered paper cards one per beat (scale 1.35 → 1 in two steps, a hard shadow, a shutter click) while the camera pulls back to reveal the whole wall (sc_photo_cascade + a paper border for plain photos).',
  params: { ground: null, cards: [], z0: 1.45, z1: 1.0, c0: [0, 0], c1: [0, 0], ease: 'outCubic', order: 0, paper: '#9C9C9C', border: 12, border_color: '#EFE8DA', grade: null },
  example: { skill: 'lib_photo_cascade', t: 0, dur: 4, cards: [] },
  expand(n, E) {
    const base = XC.SKILL.sc_photo_cascade;
    if (!base) return {};
    const r = base.expand(n, E) || {};
    for (const L of r.layers || []) {
      if (L.kind !== 'image' || !/_c\d+$/.test(L.id)) continue;
      const im = E.img(L.src);
      if (im && !im.alpha) L.border = { px: fin(n.border, 12), color: n.border_color || '#EFE8DA', radius: 2 };
      if (n.grade) L.grade = n.grade;
    }
    return r;
  },
};

// ── lib_ink_card: the EMBER ink cards on a SEE-THROUGH ink ──────────────────────────────────────────────────────────
// portrait_ink_title_card / ember_number_card / ember_quote_card / sc_ink_portrait put their words on an OPAQUE black ink field
// (the r08 reel did). A library template must never put text on a flat black ground, so this wraps any of them: the ink layer
// keeps its hairy white-rimmed tendrils but is drawn at `ink_op` (0.7 → the scene under it stays visible), and the scene named
// in `keep` (an ember_scene id) is kept alive under the ink for the whole card (the base card would end it 1.4 s in).
SK.lib_ink_card = {
  family: 'transition', dur: 3.4, inputs: ['base: the ink card skill (+ its own params)', 'keep: the ember_scene id that stays under the ink'],
  doc: 'An EMBER ink card (portrait + title, number, quote, epitaph) whose black ink is see-through: the painted scene stays visible beneath it, so the words always sit on a picture.',
  params: { base: 'portrait_ink_title_card', ink_op: 0.7, keep: null },
  example: { skill: 'lib_ink_card', t: 0, dur: 3.4, base: 'portrait_ink_title_card', photo: 'portrait' },
  expand(n, E) {
    const base = SK[n.base];
    if (!base) return {};
    const p = Object.assign({}, clone(base.params), n);
    const r = base.expand(p, E) || {};
    let tEnd = 0;
    for (const L of r.layers || []) {
      if (L.gen === 'ember_ink' && L.ink && L.ink.mode === 'ink') { L.op = fin(n.ink_op, 0.7); tEnd = Math.max(tEnd, isFinite(L.out) ? L.out : 0); }
    }
    if (n.keep && tEnd > 0) for (const L of E.find(n.keep)) { if (L.out < tEnd) { L.out = tEnd; L.fade_out = 0; } }
    return r;
  },
};

// ── lib_yt_card: yt_card_rise + a soft dark plate behind the title / view row ─────────────────────────────────────────
// The card text sits on a busy sticker wall; the plate (drawn behind the text, in front of the wall, moving with the card)
// keeps the real video title readable.
SK.lib_yt_card = {
  family: 'intro', dur: 2.2, inputs: ['thumbnail image (16:9)', 'text:title', 'text:views', 'text:meta'],
  doc: 'yt_card_rise with a translucent dark plate behind the title and the view row so the title reads on the busy icon wall.',
  params: Object.assign({}, SK.yt_card_rise ? clone(SK.yt_card_rise.params) : {}, { plate: 0.62 }),
  example: { skill: 'lib_yt_card', t: 0, src: 'card_a' },
  expand(n, E) {
    const base = SK.yt_card_rise;
    if (!base) return {};
    const r = base.expand(n, E) || {};
    const T = (r.layers || []).find(L => L.id === n.id + '_title'), C = (r.layers || []).find(L => L.id === n.id + '_chip');
    if (T && C && fin(n.plate, 0.62) > 0) {
      const w = n.w * 1.03, h = (C.y - T.y) + 150;
      r.layers.push({ id: n.id + '_plate', kind: 'rect', w, h, fill: '#0C0804', fill_alpha: fin(n.plate, 0.62), radius: 30, x: n.x + 4, y: (T.y + C.y) / 2 + 4, z: T.z + 0.002,
        in: T.in, out: T.out, keys: clone(T.keys), dof: false, order: 0, tags: ['card'], shadow: { blur: 34, dx: 0, dy: 10, alpha: 0.35 } });
    }
    return r;
  },
};

// ── lib_caption: ember_caption drawn above an ink group ───────────────────────────────────────────────────────────────
// After an ink-in transition the new set lives in an isolated SCREEN-space group (order 100+); a plain ember_caption (order 2,
// or a world layer) would be painted underneath it and never be seen. This sets the draw order of every caption layer.
SK.lib_caption = {
  family: 'text', dur: 3, inputs: ['text:caption (2-4 words a line, from the narration)'],
  doc: 'An EMBER caption (kicker + payoff, word by word) that is drawn above the ink transition group: use depth "screen" with it.',
  params: Object.assign({}, SK.ember_caption ? clone(SK.ember_caption.params) : {}, { order: 130 }),
  example: { skill: 'lib_caption', t: 1.0, depth: 'screen', lines: [{ text: 'The Plan', cap: 0.06 }] },
  expand(n, E) {
    const base = SK.ember_caption;
    if (!base) return {};
    const r = base.expand(n, E) || {};
    (r.layers || []).forEach((L, i) => { L.order = fin(n.order, 130) + (/_scrim$/.test(L.id) ? -0.001 : i * 1e-4); });
    return r;
  },
};

// ── lib_doc_strips: doc_strips_float with a CLEAR MIDDLE ──────────────────────────────────────────────────────────────
// The r06 strips cross the whole frame (including the face of the dimmed person): the text of a strip that is half behind a
// head cannot be read. This keeps every strip that is not a near / defocused one (depth >= `near`) in two columns at the sides
// (the middle `clear` of the width stays free for the face), narrows the ones that would not fit, and lets them drift slowly
// OUTWARD; the near big defocused strips (depth < near) still sweep across the person for the layered look.
SK.lib_doc_strips = {
  family: 'document', dur: 1.8, inputs: ['text:lines[] (3-10)'],
  doc: 'Paper strips with seals glide in from both edges: the readable ones sit in two side columns around the person (the face stays free), the near defocused ones sweep across.',
  params: Object.assign({}, SK.doc_strips_float ? clone(SK.doc_strips_float.params) : {}, { clear: 0.16, near: 0.8, out_drift: 0.3, edge: 120 }),
  example: { skill: 'lib_doc_strips', t: 0, lines: ['Murder of the President'] },
  expand(n, E) {
    const base = SK.doc_strips_float;
    if (!base) return {};
    const r = base.expand(n, E) || {}, W_ = E.W || 1920;
    const A = (0.5 - fin(n.clear, 0.16)) * W_, hold = fin(n.hold, 3.4);
    for (const L of r.layers || []) {
      const m = /_s(\d+)$/.exec(L.id);
      if (!m) continue;
      if (!(L.z >= fin(n.near, 0.8))) {                                    // a near strip may still cross the frame, but along its top or bottom edge, never over the face
        const v = L.at[1];
        L.at = [L.at[0], v < 0.5 ? 0.06 + v * 0.1 : 0.94 - (1 - v) * 0.1];
        continue;
      }
      const side = (+m[1]) % 2 ? 1 : -1, z = L.z;
      const edge = fin(n.edge, 120), swMax = Math.max(160, A - edge - 20);        // the camera push carries edge strips outward: keep `edge` px free
      let sw = L.w / z;
      if (sw > swMax) { sw = swMax; L.w = sw * z; }
      const half = sw / 2, lo = half + edge, hi = A - half - 10;
      let u = L.at[0] * W_;
      if (side < 0) u = hi >= lo ? Math.min(hi, Math.max(lo, u)) : A / 2;
      else { const a = W_ - hi, b = W_ - lo; u = hi >= lo ? Math.min(b, Math.max(a, u)) : W_ - A / 2; }
      L.at = [u / W_, L.at[1]];
      const off = side < 0 ? -(u + half + 60) : ((W_ - u) + half + 60);
      const ks = L.keys || {}, sh = ks.shx;
      if (sh && sh[0]) { sh[0][1] = off; }
      const te = sh && sh[1] ? sh[1][0] : L.in;
      if (ks.dx && ks.dx.length > 1) { const last = ks.dx[ks.dx.length - 1], span = last[0] - te; ks.dx[ks.dx.length - 1] = [last[0], side * fin(n.out_drift, 0.3) * fin(n.drift, 55) * span, 'linear']; }
    }
    return r;
  },
};

XC.lib = { version: '1.4' };
})();
