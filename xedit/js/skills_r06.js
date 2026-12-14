// xedit/js/skills_r06.js — the 20 effect skills learned from r06 (thevfxcobra: a 26.8 s 2.5D photo-diorama biography,
// zero hard cuts). Study: frontier_refs/xedit/study/r06/STUDY.md + skills.json. Spec: ENGINE.md "Skills API".
//
// A skill = {family, dur, params (defaults), inputs, doc, expand(node, E)}. node = params ⊕ the timeline node
// ({skill, t, dur, …}); expand returns {layers, camera, post, sfx} in scene time. Skills keep no frame state; they may
// read and end the layers earlier nodes made (E.find / E.end / E.ramp) — that is how a new world takes over.
// Conventions: tags 'plate' (backplate), 'subject' (person cut-out), 'occluder', 'text', 'title', 'doc', 'card', 'fx'.
// Positions are screen fractions at a time (`at` + `at_t`): the engine turns them into world points, so a layer sits
// where the author meant on arrival and then lives in the world (parallax, pushes). Depth z: 1 = focal plane.
(function () {
'use strict';
const SK = XC.SKILL, U = XC.U, fin = U.fin, mix = U.mix, cl = U.cl;
const clone = o => JSON.parse(JSON.stringify(o || {}));
const last = a => a.length ? a[a.length - 1] : null;
const dolly = (push, dur) => 1000 * (1 - 1 / (1 + push * dur));      // dd for a push of `push` per second (scale)
const dOf = scale => 1000 * (1 - 1 / Math.max(0.05, scale));          // absolute dolly for a focal-plane scale (1 = d 0)
// a camera move: absolute when scale_to is given (scale_from = an instant start key), else push per second
function camMove(n, t, dur) {
  const out = [];
  if (n.scale_from != null) out.push({ t, d: dOf(+n.scale_from), ease: 'hold' });
  const m = { t, dur, ease: n.ease || 'linear', dx: fin(n.drift, 0) * dur, dy: fin(n.drift_y, 0) * dur };
  if (n.scale_to != null) m.d = dOf(+n.scale_to); else m.dd = dolly(fin(n.push, 0), dur);
  out.push(m); return out;
}

// ── shared builders ──────────────────────────────────────────────────────────────────────────────────────────────
// a diorama world: blurred plate (z 2.5) + person (z 1, contact shadow) + dark foreground occluder + particles
function buildWorld(n, E, t, ta) {
  // 10-23: a world at the composition's start has nothing to fade from — its fade-in opened every such clip on black
  // after the footage cut (a 2-frame flash; 22 black signals in the Concorde self-review). Later worlds still crossfade.
  const L = [], id = n.id, fade = ta === t && t > 0.05 ? fin(n.fade_in, 0) : 0;
  if (n.plate) { const p = E.plate(n.plate, { z: n.plate_z, grade: n.grade, colors: n.plate_colors });
    Object.assign(p, { id: id + '_plate', in: t, at_t: ta, cover_from: fin(n.cover_from, t), fade_in: fade, dof_k: fin(n.plate_dof, 0.65) }); L.push(p); }
  if (n.subject) { const s = E.person(n.subject, { x: n.subject_x, face_y: n.face_y, face_h: n.face_h, h_frac: n.h_frac, bottom: n.bottom,
      z: n.subject_z, by: n.by, flip: n.flip, shadow: n.shadow });
    Object.assign(s, { id: id + '_subject', in: t, at_t: ta, fade_in: fade }); L.push(s); }
  if (n.occluder) {
    const side = n.occluder_side === 'left' ? -1 : 1, oz = fin(n.occluder_z, 0.55);
    const o = E.img(n.occluder) ? { kind: 'image', src: n.occluder }
      : { kind: 'procedural', gen: 'tree', style: 'tree', leaves: fin(n.occluder_leaves, 0), seed: id + 'tree', aspect: 1.0, lean: side > 0 ? -0.15 : 0.15, trunk_w: 0.16,
          bark: n.bark || '#2E2636', bark2: n.bark2 || '#7A6A8A', root_x: side > 0 ? 0.42 : 0.58 };
    Object.assign(o, { id: id + '_occ', z: oz, h: fin(n.occluder_h, 1.3) * H * oz, anchor: [0.5, 0.5],
      at: [side > 0 ? fin(n.occluder_x, 0.88) : 1 - fin(n.occluder_x, 0.88), 0.42], at_t: ta, in: t, fade_in: fade, tags: ['occluder'],
      dof_k: 0.35, grade: { b: fin(n.occluder_bright, 0.8), s: 0.85 } });
    L.push(o);
  }
  if (n.particles) L.push({ id: id + '_parts', kind: 'particles', type: n.particles, n: fin(n.n, 14), in: t, fade_in: 0.6, tags: ['fx'],
    colors: n.particle_colors, depth: n.particle_depth, size: n.particle_size });
  for (const x of n.extra || []) L.push(Object.assign({ in: t, at_t: ta }, x));
  return L;
}
// a top-down flat-lay: paper/map ground (z 1.2) + props with real drop shadows at z 0.6-1.0 along the drift path
function buildFlat(n, E, t, ta) {
  const L = [], r = E.rng(n.id + 'flat');
  const g = E.img(n.ground) ? E.plate(n.ground, { z: n.ground_z, grade: n.grade })
    : { kind: 'procedural', gen: 'paper', map: n.map !== false, color: n.paper || '#D8C9A6', fit: 'cover', z: n.ground_z, at: [0.5, 0.5], tags: ['plate'], opaque: true, grade: n.grade };
  Object.assign(g, { id: n.id + '_ground', in: t, at_t: ta, cover_from: ta, dof_k: 0.4 }); L.push(g);
  const props = (n.props || []).map(p => typeof p === 'string' ? { src: p } : p).filter(p => E.img(p.src) || p.gen);
  const N = props.length, dr = n.drift || [0.2, -0.25];
  props.forEach((p, i) => {
    const f = N > 1 ? i / (N - 1) : 0.5, side = i % 2 ? 1 : -1;
    const u = p.u !== undefined ? p.u : 0.5 + f * dr[0] * 1.15 + side * (0.2 + r() * 0.12), v = p.v !== undefined ? p.v : 0.5 + f * dr[1] * 1.15 + (r() - 0.5) * 0.5;
    const z = p.z !== undefined ? p.z : mix(n.props_z[0], n.props_z[1], r()), im = E.img(p.src);
    const w = fin(p.w, mix(n.prop_w[0], n.prop_w[1], r())) * z;
    const card = im && !im.alpha && p.border !== false;
    L.push({ id: `${n.id}_prop${i}`, kind: p.gen ? 'procedural' : 'image', gen: p.gen, src: p.src, w, z, rot: fin(p.rot, (r() - 0.5) * 2 * n.rot),
      at: [u, v], at_t: ta, in: t, tags: ['prop'], dof_k: 1.3,
      border: card ? { px: 9, color: '#F4EEE2', radius: 2 } : undefined,
      shadow: { blur: 16, dx: 16, dy: 22, alpha: n.shadow } });
  });
  return L;
}

// ── 1. glow_serif_title ──────────────────────────────────────────────────────────────────────────────────────────
SK.glow_serif_title = {
  family: 'text', dur: 1.95, inputs: ['text:title'],
  doc: 'Classic serif title, word by word: each word blurs in from the right under a sweeping anamorphic light streak, then the line keeps a soft white glow.',
  params: { text: 'After 6 Months', font: 'EB Garamond', weight: 500, size: 205, color: '#FFFFFF', glow: 0.6, glow_px: 26,
    word_gap: 0.33, word_in: 0.32, blur: 18, dx: 40, streak: true, glint: 0.38, pos: [0.5, 0.5], z: 0.9, exit: 0.25, shadow: 0.3 },
  example: { skill: 'glow_serif_title', t: 0.05, text: 'Two Days Later' },
  expand(n, E) {
    const t = n.t, words = String(n.text).split(/\s+/).filter(Boolean);
    return {
      layers: [{ id: n.id, kind: 'text', text: n.text, font: n.font, weight: n.weight, size: n.size, color: n.color,
        glow: { color: n.color, px: n.glow_px, alpha: n.glow }, shadow: n.shadow ? { alpha: n.shadow, blur: 20, dy: 5 } : undefined,
        z: n.z, at: n.pos, at_t: t, align: 'center', anchor: [0.5, 0.5], dof: false, in: t, out: t + n.dur, fade_out: n.exit, tags: ['text', 'title'], order: 2,
        reveal: { mode: 'word_blur', t0: t, per: n.word_gap, dur: n.word_in, blur: n.blur, dx: n.dx, streak: n.streak },
        glint: n.glint ? { pos: 0.45, alpha: n.glint, w: 0.8 } : undefined }],
      sfx: words.map((w, i) => ({ t: +(t + i * n.word_gap).toFixed(3), sound: 'shimmer_whoosh', db: -16 })),
    };
  },
};

// ── 2. swap_wipe ─────────────────────────────────────────────────────────────────────────────────────────────────
SK.swap_wipe = {
  family: 'transition', dur: 0.3, inputs: ['cutout_person:B (same person, new state)', 'backplate:B'],
  doc: 'A horizontal edge rises through the frame; below it the same person (faces aligned) appears in the new state and the backplate changes.',
  params: { subject_b: 'subject_b', plate_b: 'plate_b', grade_b: 'dusk_gold', dir: 'up', feather: 6, edge_glow: 0.5, align: 'face',
    anchor_bottom: false, bottom: 1.03, plate_mode: 'fade', plate_lead: 0.1, ease: 'smooth' },
  example: { skill: 'swap_wipe', t: 1.95, subject_b: 'man_suit', plate_b: 'mansion', grade_b: 'dusk_gold' },
  expand(n, E) {
    const t = n.t, d = n.dur, layers = [], subA = E.find('subject', t).filter(L => L.kind === 'image' || L.kind === 'procedural'), plA = E.find('plate', t);
    const A = last(subA), P = last(plA);
    if (n.plate_b) {
      const pl = E.plate(n.plate_b, { z: P ? P.z : 2.5, grade: n.grade_b });
      const lead = n.plate_mode === 'fade' ? n.plate_lead : 0;
      Object.assign(pl, { id: n.id + '_plate', in: t - lead, cover_from: t - lead, at_t: t, zrel: P ? false : undefined, dof_k: P ? fin(P.dof_k, 0.65) : 0.65 });
      if (P) { pl.at = undefined; pl.x = undefined; pl.align_to = undefined; pl.same_pos = P.id; }
      if (n.plate_mode === 'fade') pl.fade_in = d * 0.75 + lead;
      else pl.mask = { type: 'wipe', dir: n.dir, t0: t, dur: d, ease: n.ease, feather: n.feather };
      layers.push(pl);
    }
    if (n.subject_b) {
      const B = A ? { kind: 'image', src: n.subject_b, anchor: A.anchor.slice(), tags: ['subject'], shadow: clone(A.shadow), in: t,
                      align_to: n.align === 'face' ? { layer: A.id, anchor_bottom: !!n.anchor_bottom, bottom: n.bottom, at_t: t + d } : undefined,
                      keys: clone(A.keys), wobble: A.wobble, zrel: false }
                  : Object.assign(E.person(n.subject_b, {}), { in: t });
      if (A && n.align !== 'face') { B.at = A.at; B.at_t = A.at_t; B.h = A.h; B.z = A.z; B.zrel = A.zrel; }
      B.id = n.id + '_subject';
      B.mask = { type: 'wipe', dir: n.dir, t0: t, dur: d, ease: n.ease, feather: n.feather,
        edge: n.edge_glow ? { alpha: n.edge_glow, px: 3, glow: 30 } : undefined };
      layers.push(B);
    }
    // the old person is cut by the same edge (visible only above it): below the edge the new world is alone
    for (const L of subA) { E.end(L, t + d + 0.02); if (!L.mask) L.mask = { type: 'wipe', dir: n.dir, t0: t, dur: d, ease: n.ease, feather: n.feather, invert: true }; }
    for (const L of plA) E.end(L, t + d + 0.3);
    for (const L of E.find('title', t)) E.end(L, Math.min(L.out, t + 0.15), 0.22);
    return { layers, sfx: [{ t, sound: 'swoosh', db: -12 }, { t: +(t + d).toFixed(3), sound: 'low_hit', db: -10 }] };
  },
};

// ── 3. bg_swap_wipe ──────────────────────────────────────────────────────────────────────────────────────────────
SK.bg_swap_wipe = {
  family: 'transition', dur: 0.6, inputs: ['backplate:B'],
  doc: 'Only the background behind the standing people is replaced by a rising horizontal wipe (hospital → palace).',
  params: { plate_b: 'plate_b', grade_b: null, dir: 'up', feather: 10, ease: 'smooth', edge: 0 },
  example: { skill: 'bg_swap_wipe', t: 21.0, plate_b: 'palace' },
  expand(n, E) {
    const t = n.t, d = n.dur, plA = E.find('plate', t), A = last(plA);
    const pl = E.plate(n.plate_b, { z: A ? A.z : 2.5, grade: n.grade_b });
    Object.assign(pl, { id: n.id + '_plate', in: t, cover_from: t, at_t: t, zrel: A ? false : undefined, dof_k: A ? fin(A.dof_k, 0.65) : 0.65 });
    if (A) { pl.at = undefined; pl.same_pos = A.id; }
    pl.mask = { type: 'wipe', dir: n.dir, t0: t, dur: d, ease: n.ease, feather: n.feather, edge: n.edge ? { alpha: n.edge, px: 2, glow: 20 } : undefined };
    for (const L of plA) E.end(L, t + d + 0.02);
    return { layers: [pl], sfx: [{ t, sound: 'whoosh', db: -14 }] };
  },
};

// ── 4. mood_dim ──────────────────────────────────────────────────────────────────────────────────────────────────
SK.mood_dim = {
  family: 'grade', dur: 2.4, inputs: [],
  doc: 'During a slow push the backplate darkens and loses colour until the scene feels ominous; the subject stays readable.',
  params: { to_brightness: 0.5, to_saturation: 0.45, target: 'plate', subject_to: 0.85, curve: 'smooth', grade: null, push: 0, drift: 0, method: 'fill' },
  example: { skill: 'mood_dim', t: 2.3, dur: 2.3 },
  expand(n, E) {
    const t = n.t, t1 = t + n.dur, layers = [];
    const targets = E.find(n.target === 'all' ? null : n.target, t).filter(L => !['text', 'group', 'particles', 'dots', 'fill'].includes(L.kind));
    if (n.method === 'filter' || n.target === 'all') {
      for (const L of targets) { E.ramp(L, 'bright', t, t1, n.to_brightness, n.curve); E.ramp(L, 'sat', t, t1, n.to_saturation, n.curve); }
    } else if (targets.length) {
      const ref = last(targets);
      layers.push({ id: n.id + '_dim', kind: 'fill', color: '#000000', depth_of: ref.id, depth_out: true, dz: -0.02, in: t, tags: ['grade'],
        keys: { op: [[t, 0], [t1, 1 - n.to_brightness, n.curve]] } });
      if (n.to_saturation < 1) layers.push({ id: n.id + '_desat', kind: 'fill', color: '#808080', blend: 'saturation', depth_of: ref.id, depth_out: true, dz: -0.015, in: t,
        tags: ['grade'], keys: { op: [[t, 0], [t1, 1 - n.to_saturation, n.curve]] } });
    }
    if (n.target !== 'all' && n.subject_to < 1) for (const L of E.find('subject', t)) E.ramp(L, 'bright', t, t1, n.subject_to, n.curve);
    const camera = n.push || n.drift || n.scale_to != null ? camMove(n, t, n.dur) : [];
    return { layers, camera, post: n.grade ? { grade: [{ t, preset: n.grade, dur: n.dur }] } : undefined, sfx: [{ t, sound: 'low_drone_swell', db: -18 }] };
  },
};

// ── 5. doc_strips_float ──────────────────────────────────────────────────────────────────────────────────────────
SK.doc_strips_float = {
  family: 'document', dur: 1.8, inputs: ['text:lines[] (6-14)'],
  doc: 'A dozen paper strips with legal / charge lines and official seals glide in from both edges at different depths around the dimmed subject (near = big, fast, defocused).',
  params: { lines: ['Defamation', 'Extortion', 'Sexual assault', 'Intentional infliction of emotional distress', 'Assault by penetration',
    'Human trafficking', 'False imprisonment', 'Controlling or coercive behaviour'], n: 16, paper: '#ECEBE6', ink: '#1A1A1A', accent: '#B11',
    opacity: 0.8, depth_spread: [0.45, 2.2], hold: 3.4, enter: 0.45, stagger: 0.06, drift: 55, seal: 0.45, bokeh: 6, bokeh_color: '#FFC86B',
    globe: true, dim_subject: 0.8, dim_plate: 0.8 },
  example: { skill: 'doc_strips_float', t: 4.6, lines: ['Murder of the President', 'Murder of Officer J. D. Tippit'] },
  expand(n, E) {
    const t = n.t, r = E.rng(n.id), N = Math.max(1, Math.round(n.n)), layers = [], out = t + n.hold;
    const rows = [...Array(N).keys()].sort(() => r() - 0.5), depths = [...Array(N).keys()].sort(() => r() - 0.5);
    for (let i = 0; i < N; i++) {
      const z = mix(n.depth_spread[0], n.depth_spread[1], (depths[i] + r()) / N), side = i % 2 ? 1 : -1;
      const v = 0.06 + 0.88 * (rows[i] + 0.5) / N + (r() - 0.5) * 0.03, w = (340 + r() * 380), h = 44 + r() * 24;
      const u = side < 0 ? 0.14 + r() * 0.3 : 0.56 + r() * 0.3, ts = t + i * n.stagger, te = ts + n.enter;
      const sw = w / z;                                                          // ≈ screen width on arrival
      const off = side < 0 ? -(u * W + sw / 2 + 60) : ((1 - u) * W + sw / 2 + 60);
      layers.push({ id: `${n.id}_s${i}`, kind: 'procedural', gen: 'strip', text: n.lines[i % n.lines.length], w, h, z, at: [u, v], at_t: te, font_size: h * 0.36, weight: 600,
        seal: r() < n.seal ? (side < 0 ? 'right' : 'left') : false, paper: n.paper, ink: n.ink, accent: n.accent, seed: i + 1,
        op: n.opacity, in: ts, out, fade_out: 0.55, dof_k: 0.6, tags: ['doc', 'strip'],
        keys: { shx: [[ts, off], [te, 0, 'outCubic']], dx: [[te, 0], [out + 0.2, -side * n.drift * (out + 0.2 - te), 'linear']] } });
    }
    if (n.bokeh) layers.push({ id: n.id + '_bokeh', kind: 'particles', type: 'bokeh', n: n.bokeh, colors: [n.bokeh_color], in: t, out: out + 0.6, fade_in: 0.5, fade_out: 0.8, tags: ['fx'], alpha_range: [0.25, 0.5] });
    if (n.globe) layers.push({ id: n.id + '_globe', kind: 'procedural', gen: 'globe_icon', w: 64, h: 64, z: 0.85, at: [0.885, 0.74], at_t: t + 0.3, in: t + 0.3, out,
      fade_in: 0.3, fade_out: 0.5, dof: false, op: 0.85, wobble: { y: 6, x: 4, hz: 0.25 }, tags: ['fx'] });
    const sub = last(E.find('subject', t).filter(L => L.kind === 'image'));
    if (sub && n.dim_subject < 1) layers.push({ id: n.id + '_dim', kind: 'fill', color: '#000000', depth_of: sub.id, depth_out: true, dz: -0.01, in: t, out, fade_out: 0.6,
      tags: ['grade'], keys: { op: [[t, 0], [t + 0.6, 1 - n.dim_subject, 'smooth']] } });
    const sfx = []; for (let i = 0; i < N; i += 3) sfx.push({ t: +(t + i * n.stagger).toFixed(3), sound: 'paper_whoosh', db: -17 });
    return { layers, sfx };
  },
};

// ── 6. face_scan_dots ────────────────────────────────────────────────────────────────────────────────────────────
SK.face_scan_dots = {
  family: 'person', dur: 0.5, inputs: ['face landmarks (detected on the cut-out)'],
  doc: 'Small green tracking dots pop onto the face landmarks for half a second, like a recognition scan.',
  params: { color: '#3CFF7A', n: 6, size: 5, target: 'subject', per: 0.034, life: 0.42 },
  example: { skill: 'face_scan_dots', t: 6.2 },
  expand(n, E) {
    const S0 = last(E.find(n.target, n.t).filter(L => L.kind === 'image')); if (!S0) return {};
    const im = E.img(S0.src), f = im && im.face;
    const pts = f ? [f.lm[0], f.lm[1], f.lm[2], f.lm[3], f.lm[4], [f.box[0] + f.box[2] / 2, f.box[1] + f.box[3] * 1.02], [f.box[0] + f.box[2] / 2, f.box[1] + f.box[3] * 0.12]]
      : [[0.45, 0.2], [0.55, 0.2], [0.5, 0.25], [0.46, 0.29], [0.54, 0.29], [0.5, 0.34]];
    return { layers: [{ id: n.id, kind: 'dots', follow: S0.id, pts: pts.slice(0, n.n), color: n.color, size: n.size, t0: n.t, per: n.per, life: n.life,
      in: n.t, out: n.t + n.dur + 0.4, z: S0.z - 0.01, dof: false, tags: ['fx'] }], sfx: [{ t: n.t, sound: 'digital_blips', db: -20 }] };
  },
};

// ── 7. glow_card_slide ───────────────────────────────────────────────────────────────────────────────────────────
SK.glow_card_slide = {
  family: 'photo', dur: 1.9, inputs: ['photo'],
  doc: 'A photo card with a thick warm-white border and a strong golden outer glow rises from the bottom-right rotating into frame, settles tilted, then dims and recedes.',
  params: { photo: 'photo', border_px: 14, border_color: '#FFF4DC', glow: '#FFD27A', glow_px: 46, glow_alpha: 1.35, rot_from: -32, rot_to: -9,
    from: [0.95, 1.35], to: [0.44, 0.52], w_frac: 0.5, enter: 0.7, exit_at: 1.55, exit_dur: 0.45, z: 0.8, drift: 8 },
  example: { skill: 'glow_card_slide', t: 6.3, photo: 'court' },
  expand(n, E) {
    const t = n.t, te = t + n.enter, tx = t + n.exit_at, w = n.w_frac * W * n.z;
    const L = { id: n.id, kind: 'image', src: n.photo, w, border: { px: n.border_px * n.z, color: n.border_color, radius: 7 * n.z },
      glow: { color: n.glow, px: n.glow_px, alpha: n.glow_alpha, spread: 6 }, shadow: { blur: 34, dx: 14, dy: 26, alpha: 0.5 },
      z: n.z, at: n.to, at_t: te, rot: n.rot_to, dof: false, in: t, tags: ['card'],
      keys: { shx: [[t, (n.from[0] - n.to[0]) * W], [te, 0, 'outQuart']], shy: [[t, (n.from[1] - n.to[1]) * H], [te, 0, 'outQuart']],
        rot: [[t, n.rot_from - n.rot_to], [te, 0, 'outQuart']], scale: [[t, 1.12], [te, 1, 'outQuart'], [tx, 1], [tx + n.exit_dur, 0.84, 'smooth']],
        glow_a: [[tx, 1], [tx + n.exit_dur, 0, 'smooth']], op: [[tx, 1], [tx + n.exit_dur, 0.6, 'smooth']], blur: [[tx, 0], [tx + n.exit_dur, 4, 'smooth']],
        dx: [[te, 0], [tx + 2.5, n.drift * (tx + 2.5 - te), 'linear']] } };
    if (!E.img(n.photo)) Object.assign(L, { kind: 'procedural', gen: 'gradient', src: undefined, h: w * 0.66, colors: ['#c8913e', '#5a3a14'], aspect: 1.5 });
    return { layers: [L], sfx: [{ t, sound: 'whoosh', db: -14 }, { t: +te.toFixed(3), sound: 'soft_impact', db: -16 }] };
  },
};

// ── 8. rise_in_subject ───────────────────────────────────────────────────────────────────────────────────────────
SK.rise_in_subject = {
  family: 'person', dur: 0.7, inputs: ['cutout_person (or several: subjects[])'],
  doc: 'A new cut-out of a person rises from below the frame into place in front of everything; what is behind dims a little.',
  params: { subject: 'subject', subjects: null, x: 0.5, face_y: 0.4, face_h: 0.12, by: 'face', h_frac: 0.9, bottom: 1.04, from: 0.75, ease: 'outCubic',
    shadow: 0.35, dim_others: 0.85, z: 0.95, stagger: 0.08, replace: true, space: 'world' },
  example: { skill: 'rise_in_subject', t: 8.1, subject: 'arrest_photo' },
  expand(n, E) {
    const t = n.t, list = n.subjects || [{ subject: n.subject, x: n.x }], layers = [];
    const olds = n.replace ? E.find('subject', t).filter(L => L.kind === 'image' || L.kind === 'procedural') : [];
    list.forEach((s, i) => {
      const ts = t + i * n.stagger, L = E.person(s.subject, { x: fin(s.x, n.x), face_y: fin(s.face_y, n.face_y), face_h: fin(s.face_h, n.face_h), by: s.by || n.by,
        h_frac: fin(s.h_frac, n.h_frac), bottom: fin(s.bottom, n.bottom), z: fin(s.z, n.z), shadow: n.shadow, flip: !!s.flip });
      Object.assign(L, { id: `${n.id}_${i}`, in: ts, at_t: ts + n.dur, order: 1, keys: { shy: [[ts, n.from * H], [ts + n.dur, 0, n.ease]] } });
      if (n.space === 'screen') { L.space = 'screen'; L.h = L.h / Math.max(0.05, L.z); L.dof = false; }   // stays put while the world drifts
      layers.push(L);
    });
    if (n.dim_others < 1) layers.push({ id: n.id + '_dim', kind: 'fill', color: '#000000', z: 99, order: 1, in: t, tags: ['grade'],
      keys: { op: [[t, 0], [t + n.dur, 1 - n.dim_others, 'smooth']] } });
    for (const L of olds) E.end(L, t + n.dur * 0.55, 0.3);
    return { layers, sfx: [{ t, sound: 'rising_whoosh', db: -14 }] };
  },
};

// ── 9. bars_close ────────────────────────────────────────────────────────────────────────────────────────────────
SK.bars_close = {
  family: 'action', dur: 1.0, inputs: ['bars image (cut-out) or procedural bars'],
  doc: 'Dark iron cell doors slide in from the sides (near layer, big, defocused) and close over the person, then the frame goes dark.',
  params: { from: 'both', color: '#1C1A18', highlight: '#9A8566', dim_to: 0.15, z: 0.5, cover: 1.0, close: 0.67, ease: 'inOutCubic', bars: 4, bar_w: 34, image: null, hold: 0.7,
    dim_start: null, dim_dur: 0.3 },
  example: { skill: 'bars_close', t: 8.9 },
  expand(n, E) {
    const t = n.t, tc = t + n.close, z = n.z, sides = n.from === 'both' ? [-1, 1] : n.from === 'left' ? [-1] : [1];
    const pwS = (sides.length > 1 ? 0.5 : 0.82) * W * n.cover, layers = [];
    for (const side of sides) {
      const u = sides.length > 1 ? (side < 0 ? 0.25 * n.cover : 1 - 0.25 * n.cover) : (side < 0 ? 0.41 : 0.59);
      const off = side < 0 ? -(u * W + pwS / 2 + 80) : ((1 - u) * W + pwS / 2 + 80);
      const L = E.img(n.image) ? { kind: 'image', src: n.image, h: H * 1.2 * z }
        : { kind: 'procedural', gen: 'bars', w: pwS * z, h: H * 1.22 * z, bars: n.bars, bar_w: n.bar_w, color: n.color, highlight: n.highlight, lock: side < 0 ? 'right' : 'left' };
      Object.assign(L, { id: `${n.id}_${side < 0 ? 'l' : 'r'}`, z, at: [u, 0.5], at_t: tc, in: t, out: t + n.dur + n.hold, dof_k: 0.45, order: 0,
        tags: ['fx', 'bars'], keys: { shx: [[t, off], [tc, 0, n.ease]] } });
      layers.push(L);
    }
    const ds = n.dim_start != null ? t + n.dim_start : tc - 0.3, de = n.dim_start != null ? ds + n.dim_dur : t + n.dur;
    return { layers, post: { black: [[ds, null], [de, 1 - n.dim_to, 'smooth']] }, sfx: [{ t: +tc.toFixed(3), sound: 'cell_door_slam', db: -6 }] };
  },
};

// ── 10. dip_black ────────────────────────────────────────────────────────────────────────────────────────────────
SK.dip_black = {
  family: 'transition', dur: 1.05, inputs: [],
  doc: 'The image fades to full black, holds a breath, and the next scene fades up (in_s 0 = stay black: the ending).',
  params: { out_s: 0.3, hold_s: 0.35, in_s: 0.4 },
  example: { skill: 'dip_black', t: 9.9 },
  expand(n, E) {
    const a = n.t + n.out_s, b = a + n.hold_s, c = b + n.in_s, keys = [[n.t, null], [a, 1, 'smooth'], [b, 1]];
    if (n.in_s > 0) keys.push([c, 0, 'smooth']);
    return { post: { black: keys }, sfx: [{ t: +a.toFixed(3), sound: 'low_boom_tail', db: -12 }] };
  },
};

// ── 11. diorama_scene ────────────────────────────────────────────────────────────────────────────────────────────
SK.diorama_scene = {
  family: 'camera', dur: 3.8, inputs: ['backplate', 'cutout_person', 'foreground occluder cut-out (or the procedural tree)', 'particles'],
  doc: "A cut-out person inside a layered world: blurred backplate, the person, a dark foreground tree at the side, falling leaves; the camera slowly pushes and drifts with real parallax. The style's default shot; replaces the previous world.",
  params: { plate: 'plate', subject: 'subject', occluder: 'tree', occluder_side: 'right', occluder_z: 0.55, occluder_h: 1.7, occluder_x: 0.86, occluder_leaves: 0,
    plate_z: 2.5, grade: 'teal_past', subject_x: 0.42, face_y: 0.33, face_h: 0.1, by: 'face', h_frac: 0.85, bottom: 1.0, subject_z: 1,
    push: 0.04, drift: 18, drift_y: 0, ease: 'linear', scale_to: null, scale_from: null, particles: 'leaves', n: 14, fade_in: 0.45, replace: true, arrive: null, extra: [] },
  example: { skill: 'diorama_scene', t: 10.6, plate: 'field', subject: 'kid', grade: 'teal_past' },
  expand(n, E) {
    const t = n.t, ta = n.arrive != null ? +n.arrive : t;
    if (n.replace) E.endAll(ta + (ta === t ? n.fade_in : 0) + 0.02, 0);
    const layers = buildWorld(n, E, t, ta);
    return { layers, camera: camMove(n, ta, n.dur), sfx: [{ t, sound: 'wind_ambience', db: -22 }] };
  },
};

// ── 12. type_date ────────────────────────────────────────────────────────────────────────────────────────────────
SK.type_date = {
  family: 'text', dur: 0.9, inputs: ['text:date'],
  doc: 'A date in cream serif appears letter by letter, each letter fading in with a tiny rise.',
  params: { text: 'December 1, 1986', font: 'EB Garamond', weight: 500, size: 132, color: '#F2EAD8', per: 0.047, letter_in: 0.14, rise: 8,
    shadow: 0.55, glow: 0.16, pos: [0.08, 0.86], anchor: [0, 1], align: 'left', z: 0.9 },
  example: { skill: 'type_date', t: 10.7, text: 'October 18, 1939' },
  expand(n, E) {
    return { layers: [{ id: n.id, kind: 'text', text: n.text, font: n.font, weight: n.weight, size: n.size, color: n.color,
      shadow: { alpha: n.shadow, blur: 16, dy: 5 }, glow: n.glow ? { color: '#FFF6E0', px: 18, alpha: n.glow } : undefined,
      z: n.z, at: n.pos, at_t: n.t, anchor: n.anchor, align: n.align, dof: false, in: n.t, tags: ['text'], order: 2,
      reveal: { mode: 'letter_fade', t0: n.t, per: n.per, dur: n.letter_in, rise: n.rise } }],
      sfx: [{ t: n.t, sound: 'soft_ticks', db: -22, dur: +(String(n.text).length * n.per).toFixed(2) }] };
  },
};

// ── 13. stack_name_cascade ───────────────────────────────────────────────────────────────────────────────────────
SK.stack_name_cascade = {
  family: 'text', dur: 1.0, inputs: ['text:name_lines[]'],
  doc: "A person's full name stacked on 2-3 lines beside them, letters cascading in with blur, gold-cream serif with glow; the block lives in the world (drifts with the camera).",
  params: { lines: ['Emory', 'Andrew', 'Tate III'], font: 'EB Garamond', weight: 600, size: 205, color: '#F3E3B5', glow: '#FFE7A8', glow_alpha: 0.42,
    line_per: 0.03, per: 0.085, letter_in: 0.22, blur: 10, scale: 1.08, indent: [0, 30, 75], pos: [0.47, 0.1], anchor: [0, 0], leading: 0.98, z: 0.9, shadow: 0.45 },
  example: { skill: 'stack_name_cascade', t: 12.2, lines: ['Lee', 'Harvey', 'Oswald'] },
  expand(n, E) {
    return { layers: [{ id: n.id, kind: 'text', lines: n.lines, font: n.font, weight: n.weight, size: n.size, color: n.color, leading: n.leading, indent: n.indent,
      glow: { color: n.glow, px: 22, alpha: n.glow_alpha }, shadow: { alpha: n.shadow, blur: 18, dy: 6 }, z: n.z, at: n.pos, at_t: n.t, anchor: n.anchor,
      align: 'left', dof: false, in: n.t, tags: ['text', 'name'], order: 2,
      reveal: { mode: 'letter_cascade', t0: n.t, per: n.per, line_per: n.line_per, dur: n.letter_in, blur: n.blur, scale: n.scale } }],
      sfx: [{ t: n.t, sound: 'shimmer', db: -16 }] };
  },
};

// ── 14. occluder_pan ─────────────────────────────────────────────────────────────────────────────────────────────
SK.occluder_pan = {
  family: 'transition', dur: 0.75, inputs: ['foreground occluder cut-out (or the procedural trunk)', 'next: the next world (diorama params)'],
  doc: 'The camera trucks sideways and a foreground trunk crosses the lens; the next place is revealed on the other side of it (the seam follows the trunk).',
  params: { dx_px: 1900, ease: 'smooth', occluder: 'existing', occluder_z: 0.45, occluder_w: 1100, feather: 160, next: null, settle: 3.0 },
  example: { skill: 'occluder_pan', t: 14.3, next: { plate: 'hospital', subject: null, occluder_side: 'left', occluder_leaves: 0.8, grade: null } },
  expand(n, E) {
    const t = n.t, d = n.dur, tm = t + d / 2, te = t + d, layers = [], oz = n.occluder_z;
    let occ = n.occluder === 'existing' ? last(E.find('occluder', t)) : null, own = false;
    if (!occ) {                                                       // a dedicated occluder that crosses mid-pan
      occ = E.img(n.occluder) && n.occluder !== 'existing' ? { kind: 'image', src: n.occluder, h: H * 1.5 * oz }
        : { kind: 'procedural', gen: 'tree', style: 'trunk', w: n.occluder_w * oz, h: H * 1.7 * oz, leaves: 0.25, seed: n.id + 'trunk', bark: '#33293D', bark2: '#76648A', trunk_w: 0.42, root_x: 0.5, lean: 0 };
      Object.assign(occ, { id: n.id + '_occ', z: oz, at: [0.5, 0.52], at_t: tm, in: t - 0.05, out: te + 0.05, tags: ['occluder', 'fx'], dof_k: 0.5, grade: { b: 0.72 } });
      own = true;
    } else occ.out = Math.max(occ.out === Infinity ? 0 : occ.out, te + 0.05);
    const camera = [{ t, dur: d, ease: n.ease, dx: n.dx_px }];
    if (n.next) {
      const nx = Object.assign(clone(SK.diorama_scene.params), { subject: null, particles: null }, n.next, { id: n.id + '_next', fade_in: 0 });
      const oldPlate = last(E.find('plate', t));
      // the old world disappears behind the same seam (visible only LEFT of the crossing occluder); text slides out on top
      for (const L of E.find(null, t)) if (L !== occ && !L.mask && L.kind !== 'text' && L.kind !== 'group' && !L.tags.includes('grade'))
        L.mask = { type: 'wipe', dir: 'left', follow: occ.id, t0: t, dur: d, ease: n.ease, invert: true, hard: true };
      E.endAll(te + 0.02, 0, L => L === occ);
      for (const L of buildWorld(nx, E, t, te)) {
        if (L.kind === 'particles') { L.in = te; L.fade_in = 0.5; layers.push(L); continue; }   // sparse: no mask needed
        // the next world shows only to the right of the crossing occluder (its anchor is the seam, every frame)
        L.mask = { type: 'wipe', dir: 'left', follow: occ.id, t0: t, dur: d, ease: n.ease, feather: n.feather, hard: true };
        if (oldPlate && L.tags.includes('plate')) { L.depth_of = oldPlate.id; L.dz = -0.002; }
        layers.push(L);
      }
      camera.push({ t: te, dur: n.settle, ease: 'linear', dd: dolly(nx.push, n.settle), dx: nx.drift * n.settle });
    }
    if (own) layers.push(occ); else E.end(occ, te + 0.05);
    return { layers, camera, sfx: [{ t: +tm.toFixed(3), sound: 'fast_whoosh', db: -10 }] };
  },
};

// ── 15. floating_doc_card ────────────────────────────────────────────────────────────────────────────────────────
SK.floating_doc_card = {
  family: 'document', dur: 3.5, inputs: ['document image, or fields for the generated certificate (title, name, date, place)'],
  doc: 'A single official document (birth certificate) floats in front of a building, gently drifting, then fades.',
  params: { doc: null, title: 'Certificate of Birth', name: 'Andrew Emory Tate', fields: null, w_frac: 0.17, tilt_deg: 2, shadow: 0.5, pos: [0.5, 0.36],
    z: 0.95, float_hz: 0.3, float_px: 6, fade_in: 0.4, fade_out: 0.5, paper: '#F3ECD8', arrive: null },
  example: { skill: 'floating_doc_card', t: 14.8, name: 'Lee Harvey Oswald', fields: [['Date of birth', '18 October 1939'], ['Place', 'New Orleans, Louisiana']] },
  expand(n, E) {
    const w = n.w_frac * W * n.z;
    const L = E.img(n.doc) ? { kind: 'image', src: n.doc, w } : { kind: 'procedural', gen: 'document', w, h: w * 0.78, title: n.title, name: n.name,
      fields: n.fields || undefined, paper: n.paper, seed: n.id };
    Object.assign(L, { id: n.id, z: n.z, at: n.pos, at_t: n.arrive != null ? +n.arrive : n.t, rot: n.tilt_deg, in: n.t, out: n.t + n.dur, fade_in: n.fade_in, fade_out: n.fade_out,
      shadow: { blur: 18, dx: 8, dy: 14, alpha: n.shadow }, wobble: { y: n.float_px, x: n.float_px * 0.6, rot: 0.7, hz: n.float_hz }, dof: false, tags: ['doc'] });
    return { layers: [L], sfx: [] };
  },
};

// ── 16. pair_close_pullback ──────────────────────────────────────────────────────────────────────────────────────
SK.pair_close_pullback = {
  family: 'person', dur: 0.8, inputs: ['cutout_person:L', 'cutout_person:R'],
  doc: 'Two people enter as huge close-ups from the left and right edges facing each other, then step back (real perspective) into a two-shot.',
  params: { left: 'left', right: 'right', from_z: 0.38, to_z: 1, gap: 0.12, face_y: 0.4, face_h: 0.075, by: 'height', h_frac: 0.78, bottom: 1.01,
    slide: 0.27, hold: 0.2, ease: 'smooth', flip_left: false, flip_right: false, fade_docs: true, pull: 40, shadow: 0.3 },
  example: { skill: 'pair_close_pullback', t: 17.9, left: 'mother', right: 'father' },
  expand(n, E) {
    const t = n.t, te = t + n.dur, layers = [];
    for (const [k, side] of [['left', -1], ['right', 1]]) {
      const P = E.person(n[k], { x: 0.5 + side * n.gap, face_y: n.face_y, face_h: n.face_h, by: n.by, h_frac: n.h_frac, bottom: n.bottom,
        z: n.to_z, flip: !!n['flip_' + k], dof: false, shadow: n.shadow });
      // the close-ups slide in from the edges and hold a beat, then step back (smooth: no 3x-speed start)
      Object.assign(P, { id: `${n.id}_${k}`, in: t, at_t: te, order: 1,
        keys: { z: [[t, n.from_z], [t + n.hold, n.from_z], [te, n.to_z, n.ease]], shx: [[t, side * W * 0.42], [t + n.slide, 0, 'outCubic']] } });
      layers.push(P);
    }
    if (n.fade_docs) for (const L of E.find('doc', t)) E.end(L, Math.min(L.out, te + 0.15), 0.6);
    return { layers, camera: [{ t, dur: n.dur + 0.5, ease: 'outCubic', dd: -n.pull }], sfx: [{ t, sound: 'whoosh', db: -14 }] };
  },
};

// ── 17. tilt_to_flatlay ──────────────────────────────────────────────────────────────────────────────────────────
SK.tilt_to_flatlay = {
  family: 'transition', dur: 0.5, inputs: ['next: flat-lay params (ground, props)'],
  doc: 'The scene slides down out of frame while a top-down tabletop collage comes in from above, like the camera tilting down onto a desk (every depth moves together: a tilt has no parallax).',
  params: { ease: 'smooth', next: null },
  example: { skill: 'tilt_to_flatlay', t: 21.9, next: { ground: 'map', props: ['poster', 'poppy', 'roundel', 'cap'] } },
  expand(n, E) {
    const t = n.t, te = t + n.dur, layers = [];
    const camera = [{ t, dur: n.dur, ease: n.ease, sy: H }, { t: te + 0.001, sy: 0, ease: 'hold' }];
    if (n.next) {
      const fl = Object.assign(clone(SK.flatlay_collage_pan.params), n.next, { id: n.id + '_flat' });
      E.endAll(te + 0.0005, 0);                                    // gone before the camera's sy snaps back
      for (const L of buildFlat(fl, E, t, te + 0.01)) {             // the new world comes in on top (order 0.5)
        L.shift = [0, -H]; L.order = 0.5; L.keys = Object.assign(L.keys || {}, { shy: [[te, -H], [te + 0.001, 0, 'hold']] }); layers.push(L); }
      camera.push({ t: te + 0.001, dur: fl.dur, ease: fl.ease, dx: fl.drift[0] * W, dy: fl.drift[1] * H });
    }
    return { layers, camera, sfx: [{ t: +(t + n.dur / 2).toFixed(3), sound: 'whoosh', db: -12 }] };
  },
};

// ── 18. flatlay_collage_pan ──────────────────────────────────────────────────────────────────────────────────────
SK.flatlay_collage_pan = {
  family: 'collage', dur: 2.8, inputs: ['ground texture (map/paper) or the procedural old map', '6-10 prop cut-outs / photos'],
  doc: 'Top-down collage of period objects on an old map with real drop shadows; the camera drifts diagonally, near props move faster and blur.',
  params: { ground: 'ground', props: [], drift: [0.3, -0.38], props_z: [0.62, 0.95], ground_z: 1.2, shadow: 0.45, grade: 'warm_film', prop_w: [360, 600],
    rot: 16, ease: 'inOutSine', map: true, replace: true, fade_in: 0.4 },
  example: { skill: 'flatlay_collage_pan', t: 22.4, ground: 'map', props: ['poster', 'poppy', 'roundel', 'cap', 'bill', 'baseball'] },
  expand(n, E) {
    const t = n.t;
    if (n.replace) E.endAll(t + n.fade_in + 0.02, 0);
    const layers = buildFlat(n, E, t, t);
    if (n.fade_in) layers.forEach(L => { L.fade_in = n.fade_in; });
    return { layers, camera: [{ t, dur: n.dur, ease: n.ease, dx: n.drift[0] * W, dy: n.drift[1] * H }] };
  },
};

// ── 19. particles_leaves ─────────────────────────────────────────────────────────────────────────────────────────
SK.particles_leaves = {
  family: 'atmosphere', dur: 0, inputs: [],
  doc: 'Small leaves drift down through the scene at several depths (in front of and behind the subject). type: leaves | dust | embers | snow | ash | sparks | paper.',
  params: { type: 'leaves', n: 22, color: ['#D8A84A', '#B07A32', '#9DBF5A'], depth: [0.5, 2.0], speed: [60, 120], sway: 40, size: [30, 58], until: null, fade: 0.6 },
  example: { skill: 'particles_leaves', t: 10.6, until: 22.0 },
  expand(n, E) {
    const out = n.until != null ? +n.until : (n.dur > 0 ? n.t + n.dur : undefined);
    return { layers: [{ id: n.id, kind: 'particles', type: n.type, n: n.n, colors: n.color, depth: n.depth, speed: n.speed, sway: n.sway, size: n.size,
      in: n.t, out, fade_in: n.fade, fade_out: out !== undefined ? n.fade : 0, tags: ['fx'] }] };
  },
};

// ── 20. bokeh_discs ──────────────────────────────────────────────────────────────────────────────────────────────
SK.bokeh_discs = {
  family: 'atmosphere', dur: 0, inputs: [],
  doc: 'A few large soft gold or green out-of-focus light discs float slowly at the frame edges (optionally with a soft light leak).',
  params: { n: 6, color: '#FFC86B', size: [60, 180], alpha: [0.25, 0.45], speed: [5, 15], area: 'edges', until: null, fade: 0.6, leak: null },
  example: { skill: 'bokeh_discs', t: 15.0, color: '#7CFF9A', until: 17.9, leak: { color: '#5CFF8A', at: [0.85, 0.9], r: 520, alpha: 0.35 } },
  expand(n, E) {
    const out = n.until != null ? +n.until : (n.dur > 0 ? n.t + n.dur : undefined), layers = [];
    layers.push({ id: n.id, kind: 'particles', type: 'bokeh', n: n.n, colors: Array.isArray(n.color) ? n.color : [n.color], size: n.size, alpha_range: n.alpha,
      speed: n.speed, area: n.area, in: n.t, out, fade_in: n.fade, fade_out: out !== undefined ? n.fade : 0, tags: ['fx'] });
    if (n.leak) layers.push({ id: n.id + '_leak', kind: 'leak', space: 'screen', color: n.leak.color || n.color, at: n.leak.at || [0.85, 0.85], r: fin(n.leak.r, 520),
      alpha: fin(n.leak.alpha, 0.3), in: n.t, out, fade_in: n.fade, fade_out: out !== undefined ? n.fade : 0, tags: ['fx'],
      wobble: { x: 60, y: 30, hz: 0.12 } });
    return { layers };
  },
};

// ── utility: camera_drift (the camera never stops: a slow push / truck between the beats) ──────────────────────────
SK.camera_drift = {
  family: 'camera', dur: 3.0, inputs: [],
  doc: 'A slow push and/or lateral drift of the whole camera between beats (push = scale gain per second; drift = px/s on the focal plane).',
  params: { push: 0.03, drift: 14, drift_y: 0, ease: 'linear', scale_to: null },
  example: { skill: 'camera_drift', t: 18.7, dur: 2.3, push: 0.025, drift: -12 },
  expand(n, E) { return { camera: camMove(n, n.t, n.dur) }; },
};

XC.r06 = { buildWorld, buildFlat };
})();
