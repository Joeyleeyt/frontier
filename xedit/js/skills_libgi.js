// xedit/js/skills_libgi.js — the GAMBIT + INTEL template LIBRARY's tiny adapters (xedit/library/gambit.json, intel.json).
// Pure glue, no per-video code: a library template is data that maps slots onto the skills of the pack files; this file only
// holds what a template cannot say with data alone.
//  • lib_gb        wraps ANY GAMBIT pack skill (gb_* compositions, year_landmark_card, …) and re-skins the layers it returns with
//                  the video's BRAND (accent = the red of titles / stamps / boards, accent2 = the Klein blue of banners / windows /
//                  stage, ink = numerals, ground = the grey paper, display_font / text_font = Anton / Courier Prime): the pack hard-codes
//                  its palette in generators and in compositions that expose no colour param. With the family's default brand the
//                  output is the pack's own, untouched.
//  • lib_end       closes a template instance: every layer still alive at its time ends there.
//  • lib_ix        wraps ANY INTEL pack skill and maps the faces it hard-codes (InterVar, Lora) onto the brand's faces.
//  • lib_gb_layers raw layers written with the pack palette, re-skinned the same way (templates that build a poster from generators).
//  • lib_gb_fx     registers the pack's whole-frame effects / windows for templates built from raw layers: shake, defocus, smear, dim,
//                  flash (frame effects), blur (sub-pose motion blur window), cut (a poster boundary: no blur across it), blueprint
//                  (the faint blue-stage rules), black.
//  • lib_gb_memo   redaction_memo that works out the black bars from WORDS: every line is struck through except the one word to keep.
// Bundle position: after the pack files (expand.py puts "libgi" after "lib"); the adapters look the skills they wrap up when they EXPAND.
(function () {
'use strict';
const SK = XC.SKILL, U = XC.U, fin = U.fin, cl = U.cl, mixCol = U.mixCol, colStr = U.colStr;
const clone = o => JSON.parse(JSON.stringify(o == null ? {} : o));
const isObj = v => v && typeof v === 'object' && !Array.isArray(v);

// ── the GAMBIT palette (skills_gambit.js PAL) and how each colour follows the brand ─────────────────────────────────
const GB = { accent: '#B00020', accent2: '#0A14B8', ink: '#131216', ground: '#9C9C9C', display_font: 'Anton', text_font: 'Courier Prime' };
const RED = ['#610009', '#3D0005', '#1A0005'];                                   // board, board_dk, shadow_red: darker shades of the accent
const BLUE = ['#1A30A6', '#2B40C0', '#0E1A6A', '#1A2BE0', '#1D3DAE', '#2948C5'];  // stage, hot spot, edge, print blue, token, token light: shades of accent2
const lum = c => { const a = U.rgb(c); return 0.299 * a[0] + 0.587 * a[1] + 0.114 * a[2]; };
const same = (a, b) => String(a || '').toLowerCase() === String(b || '').toLowerCase();
function shade(base, def, x) {                                                   // `x` (a shade of `def`) re-made as a shade of `base`
  const f = lum(x) / Math.max(1, lum(def)), a = U.rgb(base), lo = 0;
  return colStr([cl(a[0] * f, lo, 255), cl(a[1] * f, lo, 255), cl(a[2] * f, lo, 255), 1]);
}
const lighten = (c, f) => colStr(mixCol(c, '#FFFFFF', f)), darken = (c, f) => colStr(mixCol(c, '#000000', f));
function gbMap(b) {
  const m = {}, map = {};
  const accent = b.accent || GB.accent, accent2 = b.accent2 || GB.accent2, ink = b.ink || GB.ink;
  if (!same(accent, GB.accent)) { m[GB.accent.toLowerCase()] = accent; for (const x of RED) m[x.toLowerCase()] = shade(accent, GB.accent, x); }
  if (!same(accent2, GB.accent2)) { m[GB.accent2.toLowerCase()] = accent2; for (const x of BLUE) m[x.toLowerCase()] = shade(accent2, GB.accent2, x); }
  if (!same(ink, GB.ink)) m[GB.ink.toLowerCase()] = ink;
  const fonts = {};
  if (b.display_font && b.display_font !== GB.display_font) fonts[GB.display_font] = b.display_font;
  if (b.text_font && b.text_font !== GB.text_font) fonts[GB.text_font] = b.text_font;
  map.colors = m; map.fonts = fonts; map.accent = accent; map.accent2 = accent2; map.ground = b.ground || GB.ground;
  map.custom = { accent: !same(accent, GB.accent), accent2: !same(accent2, GB.accent2), ground: !same(map.ground, GB.ground) };
  return map;
}
function skinValue(v, map, key) {
  if (typeof v === 'string') {
    if (key === 'font') return map.fonts[v] || v;
    const k = v.toLowerCase();
    return Object.prototype.hasOwnProperty.call(map.colors, k) ? map.colors[k] : v;
  }
  if (Array.isArray(v)) return v.map(x => skinValue(x, map, key));
  if (isObj(v)) { for (const k of Object.keys(v)) { if (k === 'children') { skinLayers(v[k], map); continue; } v[k] = skinValue(v[k], map, k); } return v; }
  return v;
}
function skinLayers(layers, map) {
  for (const L of layers || []) {
    for (const k of Object.keys(L)) { if (k === 'children') skinLayers(L.children, map); else if (k !== 'keys' && k !== 'mask' && k !== 'src') L[k] = skinValue(L[k], map, k); }
    if (L.kind === 'procedural') {                                               // generators that read their palette from PAL unless the layer says otherwise
      if (L.gen === 'gb_stage' && map.custom.accent2) { if (L.c_mid === undefined) L.c_mid = map.colors['#1a30a6']; if (L.c_hot === undefined) L.c_hot = map.colors['#2b40c0']; if (L.c_edge === undefined) L.c_edge = map.colors['#0e1a6a']; }
      if (L.gen === 'gb_board' && map.custom.accent) { if (L.c_a === undefined) L.c_a = map.colors['#610009']; if (L.c_b === undefined) L.c_b = map.colors['#3d0005']; }
      if (L.gen === 'gb_pedestal' && map.custom.accent2 && L.color === undefined) L.color = map.colors['#1d3dae'];
      if (L.gen === 'gb_paper' && map.custom.ground && L.colors === undefined) { const g = map.ground; L.colors = [lighten(g, 0.58), lighten(g, 0.27), g, darken(g, 0.33)]; }
    }
  }
}
// defaults ⊕ node, nested objects merged one level deep (what the core does for a skill's own params)
function merged(def, n) { const p = clone(def); for (const k in n) p[k] = isObj(p[k]) && isObj(n[k]) ? Object.assign({}, p[k], n[k]) : n[k]; return p; }

SK.lib_gb = {
  family: 'collage', dur: 3, inputs: ['wrap: a GAMBIT pack skill id (+ its own params)', 'brand: {accent, accent2, ink, ground, display_font, text_font}'],
  doc: 'Any GAMBIT composition (gb_title_card, year_landmark_card, redaction_memo …) re-skinned with the video\'s brand: the red, the Klein blue, the numeral ink, the paper grey and the two faces follow the brand tokens; with the family default brand it is the pack\'s own picture.',
  params: { wrap: 'gb_title_card', brand: {} },
  example: { skill: 'lib_gb', t: 0, dur: 3, wrap: 'gb_title_card', title: 'THE ARSENAL' },
  expand(n, E) {
    const base = SK[n.wrap];
    if (!base || n.wrap === 'lib_gb') return {};
    const p = merged(base.params, n);
    const r = base.expand(p, E) || {};
    skinLayers(r.layers, gbMap(n.brand || {}));
    return r;
  },
};

// ── lib_gb_layers: RAW layers written with the GAMBIT palette, re-skinned like a pack skill's output ───────────────────
SK.lib_gb_layers = {
  family: 'collage', dur: 3, inputs: ['layers: raw XCOMP layers written with the pack palette (#B00020, #0A14B8, #131216 …)', 'brand'],
  doc: 'Raw layers of a library template (a stamp, a torn strip, a stage, a calendar of its own) passed through the same brand skin as the pack skills: the pack palette in them follows the video\'s brand.',
  params: { layers: [], brand: {} },
  example: { skill: 'lib_gb_layers', t: 0, dur: 3, layers: [] },
  expand(n, E) { const L = clone(n.layers); if (!Array.isArray(L)) return {}; skinLayers(L, gbMap(n.brand || {})); return { layers: L }; },
};

// ── lib_gb_fx: the pack's frame effects and windows for raw-layer templates ─────────────────────────────────────────
function G_() { return XC.gambit && XC.gambit.G; }
SK.lib_gb_fx = {
  family: 'transition', dur: 0.2, inputs: ['kind: shake | defocus | smear | dim | flash | blur | cut | blueprint | black'],
  doc: 'Registers one GAMBIT whole-frame effect for a time window: shake (a 2-step shake on an impact), defocus (the poster goes soft before a cut), smear (a directional streak), dim, flash, blur (a sub-pose motion-blur window for a fast move), cut (a poster boundary: nothing is blurred across it), blueprint (the faint rules on the blue stage), black (fade to black).',
  params: { kind: 'shake', amp: 9, px: 12, dir: [1, 0], a: 0.3, n: 5, span: 0.9, a0: 0, a1: 1, ease: null, hold: false, pend: null },
  example: { skill: 'lib_gb_fx', t: 1, dur: 0.2, kind: 'shake' },
  expand(n, E) {
    const G = G_(); if (!G || E.sandbox) return {};
    const f = G.fps || 15, a = Math.round(n.t * f) / f, b = Math.max(a + 1 / f, n.t + n.dur - 0.002), k = n.kind;
    if (k === 'cut') G.cuts.push(n.t);
    else if (k === 'blur') G.blur.push({ t0: a, t1: b, n: n.n, span: n.span });
    else if (k === 'blueprint') G.blueprint.push({ t0: n.t, t1: n.t + n.dur });
    else if (k === 'black') G.black.push({ t0: a, t1: b, a0: n.a0, a1: n.a1, ease: n.ease || 'inQuad', hold: !!n.hold });
    else if (k === 'shake') G.fx.push({ type: 'shake', t0: a, t1: b, amp: n.amp });
    else if (k === 'defocus') G.fx.push({ type: 'defocus', t0: a, t1: b, pend: n.pend != null ? n.pend : b - 1 / f, px0: 0, px1: n.px, ease: n.ease || 'inQuad' });
    else if (k === 'smear') G.fx.push({ type: 'smear', t0: a, t1: b, pend: n.pend != null ? n.pend : b - 1 / f, px1: n.px, dir: n.dir, ease: n.ease || 'inCubic' });
    else if (k === 'dim') G.fx.push({ type: 'dim', t0: a, t1: b, pend: n.pend != null ? n.pend : a + 0.5, a: n.a, ease: n.ease || 'smooth' });
    else if (k === 'flash') G.fx.push({ type: 'flash', t0: a, t1: b, a: n.a, ease: n.ease || 'outQuad' });
    return {};
  },
};

// ── lib_gb_memo: redaction_memo with the bars worked out from the words ─────────────────────────────────────────────
SK.lib_gb_memo = {
  family: 'document', dur: 3.4, inputs: ['lines: the typed factual lines', 'keep_word: the one word that is not struck out'],
  doc: 'The classified memo: the lines type on a plain sheet, black bars strike through every word except one (`keep_word`), which turns red; the speaker sits in a torn blue circle. The bar ranges are computed from the words.',
  params: Object.assign({}, SK.redaction_memo ? clone(SK.redaction_memo.params) : {}, { keep_word: '', first_bar: 1.5, bar_step: 0.28, brand: {} }),
  example: { skill: 'lib_gb_memo', t: 0, dur: 3.4, lines: ['MISSILES IN TURKEY', 'TO BE WITHDRAWN'], keep_word: 'TURKEY' },
  expand(n, E) {
    const base = SK.redaction_memo; if (!base) return {};
    const p = merged(base.params, n), lines = (p.lines || []).map(String), kw = String(n.keep_word || '').toLowerCase(), bars = [];
    let keep = null, k = 0;
    lines.forEach((s, i) => {
      const at = n.first_bar + (k++) * n.bar_step, j = kw ? s.toLowerCase().indexOf(kw) : -1;
      if (j >= 0 && !keep) { keep = [i, j, j + kw.length]; if (j > 0) bars.push([i, 0, j, at]); if (j + kw.length < s.length) bars.push([i, j + kw.length, s.length, at + 0.07]); }
      else bars.push([i, 0, s.length, at]);
    });
    p.redact = bars; p.keep = keep; if (keep) p.keep_at = Math.min(n.dur - 0.5, n.first_bar + (k + 0.5) * n.bar_step);
    const r = base.expand(p, E) || {};
    skinLayers(r.layers, gbMap(n.brand || {}));
    return r;
  },
};

// ── lib_ix: any INTEL pack skill with the video's faces ─────────────────────────────────────────────────────────────────
// The r02 / r03 devices hard-code their faces inside generators and typed blocks (the dossier panel and the badge plates are InterVar,
// the encyclopedia paragraph Lora): one video = one identity, so the template maps the pack's faces onto the brand's two faces.
SK.lib_ix = {
  family: 'collage', dur: 3, inputs: ['wrap: an INTEL pack skill id (+ its own params)', 'fonts: {pack face: brand face}'],
  doc: 'Any INTEL composition (dossier_card, neon_emblem_badge, network_board …) with the faces it hard-codes replaced by the brand faces ({"InterVar": text_font, "Lora": text_font}): text layers and the label plates it draws follow the map.',
  params: { wrap: 'dossier_card', fonts: {} },
  example: { skill: 'lib_ix', t: 0, dur: 3, wrap: 'dossier_card', fonts: {} },
  expand(n, E) {
    const base = SK[n.wrap];
    if (!base || n.wrap === 'lib_ix') return {};
    const p = merged(base.params, n), F = n.fonts || {};
    const r = base.expand(p, E) || {};
    const walk = L => {
      if (L.font && F[L.font]) L.font = F[L.font];
      if (L.gen === 'ix_plate' && !L.font && F.InterVar) L.font = F.InterVar;          // the plate draws its caps text in InterVar unless told otherwise
      (L.children || []).forEach(walk);
    };
    (r.layers || []).forEach(walk);
    return r;
  },
};

// ── lib_end: close a template instance ─────────────────────────────────────────────────────────────────────────────────
// Several INTEL skills leave their layers alive for the rest of the film (dossier_card, map_pin_callout …). A template ends with this node
// at its last instant: every layer still alive then ends there, so a composed film starts the next instance on a clean world.
SK.lib_end = {
  family: 'transition', dur: 0, inputs: [],
  doc: 'Ends every layer that is still alive at its time (the instance end): the world a template built does not leak into the next one.',
  params: {},
  example: { skill: 'lib_end', t: 3 },
  expand(n, E) { if (!E.sandbox) E.endAll(n.t, 0); return {}; },
};

XC.libgi = { version: '1.3', gbMap, skinLayers };
})();
