// fx_paper — the static screen-space PARCHMENT overlay (STYLE_BIBLE 5d, ENGINE_REQUIREMENTS 0.1): multiply, +-5-7 % at
// the edges / +-2-3 % centre, creases near the L/R edges, foxing specks, ink dots; ON in 2 frames with the ledger book
// (#84), OFF on the transition that removes it (flash-wash / whip). Over the map and the stickers, UNDER the 2D overlay
// canvas (HUD, book, pills are not stained). Ref windows 23.4-31.5, 77.6-84.1, 322.0-332.7, 508.6-520.4.
// beat: {t, until, alpha:1, ramp:0.067 (2 frames, both ends), pre:{t, alpha:0.3} (optional weak pre-phase from pre.t),
//        seed:null (default timeline seed)}
export function create(beat, ctx) {
  const a1 = beat.alpha ?? 1, ramp = beat.ramp ?? 2 / 30, seed = beat.seed ?? ctx.seed;
  const pre = beat.pre || null;
  return {
    update(t) {
      let a = 0;
      if (pre && t >= pre.t && t < beat.t) a = (pre.alpha ?? 0.3) * Math.min(1, (t - pre.t) / 0.5);
      if (t >= beat.t) {
        a = Math.max(a, a1 * Math.min(1, (t - beat.t) / ramp));
        if (beat.until != null) a *= 1 - Math.max(0, Math.min(1, (t - beat.until) / ramp));
      }
      if (a > 0) ctx.map.raw.setPaper(a, seed);
    },
    dispose() {},
  };
}
