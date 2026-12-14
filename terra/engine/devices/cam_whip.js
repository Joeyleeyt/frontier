// #05 cam_whip (camtext) — whip push / pull with defocus (ref 162.1-162.6, 211.6-213.4, 476.2-477.2 x6 in, 491.2-492.0).
// Motion: engine/camera.js MOVES.cam_whip (0.12 s opposite move x0.93, expo-in to the split at 30 %, long expo-out tail,
// x1.8-5 in / x0.15-0.55 out). This module: full-frame DEFOCUS of the map layer over the fastest 0.15-0.45 s
// (gaussian ~1.5 % W at the peak; HUD / overlay canvas stays sharp) — swap stickers under it — and the WHOOSH whose peak lands on
// the rush (t + anticipation + split * (dur - anticipation), fix-camtext).
// beat: {t, device:'cam_whip', to:{...} | zoom:2.5 | zoom:0.3, roll_by:10, dur:1.0, anticipation:0.12, split:0.3,
//        defocus:14 (sigma px at the peak; 0 = off), sfx:'whoosh', sfx_anchor:0.22}
export function create(beat, ctx) {
  const dur = beat.dur ?? 1.0, ta = beat.anticipation ?? 0.12, peak = beat.defocus ?? 14, sp = beat.split ?? 0.3;
  // whoosh PEAK (kit anchor ~0.22 s after its start) on the whip's fastest moment (after the anticipation, at the split)
  // - it used to start at t - 0.2 and peak ~0.25 s before the rush (fix-camtext, same fix as tr_crash_zoom_skin)
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'whoosh', +(beat.t + ta + sp * Math.max(0.05, dur - ta) - (beat.sfx_anchor ?? 0.22)).toFixed(3), beat.db ?? -6);
  return {
    update(t) {
      const x = (t - beat.t - ta) / Math.max(0.05, dur - ta); if (x < -0.1 || x > 1 || peak <= 0) return;
      const p = ctx.post.p; p.defocus = Math.max(p.defocus || 0, peak * Math.exp(-Math.pow((x - sp) / 0.14, 2)));
    },
    dispose() {},
  };
}
