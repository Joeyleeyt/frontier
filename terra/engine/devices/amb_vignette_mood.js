// #101 amb_vignette_mood (camtext) — vignette + mood track (STYLE_BIBLE 5a/5b, dark beat T10).
// normal: vignette corners .70 (BR .58) flat to r .95 (post defaults) · tense: corners .45-.50 of centre, inner r .55 ·
// grim/dark: corners ~.27, exposure x0.53, sat x0.85, HUD x0.4 · spotlight: everything outside the subject x0.65.
// ON: corners first (0.4 s), centre darkening (inner radius + exposure) follows 0.2 -> 0.8 s; OFF: together 0.4 s
// (usually riding the next camera move). A mood holds until `until` or the next mood beat / tracks.mood entry.
// beat: {t, device:'amb_vignette_mood', mood:'tense'|'grim'|'dark'|'spotlight'|'normal', in:0.4, out:0.4, until,
//        at:{lon,lat} (spotlight subject) | x,y, r:260, amt:0.35}
import { seg } from '../lib/textkit.js';

const MOODS = {
  normal: null,
  tense: { vignette: 0.52, vignette_radius: 0.55, vignette_soft: 0.85, exposure: 1, sat: 0.9, hud_dim: 0.85 },
  grim: { vignette: 0.70, vignette_radius: 0.55, vignette_soft: 0.85, exposure: 0.54, sat: 0.85, hud_dim: 0.4 },
};
MOODS.dark = MOODS.grim;
export function create(beat, ctx) {
  const mood = beat.mood || 'tense', M = MOODS[mood], tin = beat.in ?? 0.4, tout = beat.out ?? 0.4;
  // end = explicit until, else the next mood entry (beats or tracks.mood)
  let end = beat.until ?? null;
  if (end == null) {
    const all = (ctx.timeline.beats || []).filter(b => b.device === 'amb_vignette_mood').concat((ctx.timeline.tracks || {}).mood || []);
    for (const b of all) if (b.t > beat.t + 1e-6 && (end == null || b.t < end)) end = b.t;
  }
  return {
    update(t) {
      if (t < beat.t || (!M && mood !== 'spotlight')) return;
      const off = end != null ? 1 - seg(t, end, end + tout) : 1; if (off <= 0) return;
      const corners = seg(t, beat.t, beat.t + tin) * off, centre = seg(t, beat.t + tin * 0.5, beat.t + tin * 2) * off;
      const p = ctx.post.p, L = (k, v, w) => { p[k] = p[k] + (v - p[k]) * w; };
      if (M) {
        L('vignette', M.vignette, corners); L('vignette_soft', M.vignette_soft, corners);
        L('vignette_radius', M.vignette_radius, centre); L('exposure', M.exposure, centre); L('sat', M.sat, centre); L('hud_dim', M.hud_dim, centre);
      } else {                                                      // spotlight
        let x = beat.x ?? 960, y = beat.y ?? 540;
        if (beat.at) { const q = ctx.project(beat.at.lon, beat.at.lat, 0); x = q.x; y = q.y; }
        p.spotlight = { x, y, r: beat.r ?? 260, soft: beat.soft ?? 180, amt: (beat.amt ?? 0.35) * Math.min(corners, 1) };
      }
    },
    dispose() {},
  };
}
