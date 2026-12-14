// #12 tr_terrain_plunge (camtext) — 2D -> 3D terrain dive and rise back (T3/T3b, ref 4.10-6.95).
// Camera + displacement: engine/camera.js MOVES.tr_terrain_plunge (pitch 0 -> 54 inOutSine 0.8 s from +0.2, log-zoom x22
// inOutSine 1.2 s, yaw -14, exag 0 -> 3 tied to the pitch, hold with -3 deg/s orbit + x1.04 creep, rise: pitch inOutSine
// 0.67 s, zoom inOutCubic 0.85 s back to EXACTLY the 2D framing, 0.2 s freeze). The 3D "satellite" grade fades in with
// exag (mapshader). This module: RADIAL ZOOM BLUR proportional to the camera's log-zoom velocity (ref 4.4-4.8 dive and
// 6.27-6.70 rise "heavy blur"; per-frame scale 1.16 -> ~7 % radial smear), a small defocus while pitching fast, and the
// AIR whooshes (dive + rise, leading by 0.15 s).
// beat: {t, device:'tr_terrain_plunge', target:{lon,lat}, exag:3, pitch:54, yaw:-14, zoom:22, dive:1.2, hold:1.2,
//        orbit:-3, creep:1.04, rise:0.85, freeze:0.2, blur:1 (radial blur gain), sfx:'air'}
export function create(beat, ctx) {
  const P = Object.assign({ dive: 1.2, hold: 1.2, rise: 0.85 }, beat.plunge || {}, beat), gain = beat.blur ?? 1, fps = ctx.fps;
  if (beat.sfx !== false) { ctx.sfx(beat.sfx || 'air', beat.t - 0.15, beat.db ?? -4); ctx.sfx(beat.sfx || 'air', beat.t + P.dive + P.hold - 0.15, beat.db ?? -6); }
  return {
    update(t) {
      const tau = t - beat.t; if (tau < 0 || tau > P.dive + P.hold + P.rise + 0.1) return;
      const m = ctx.rig.motion(t), per = Math.abs(m.zoom) / fps, p = ctx.post.p;
      if (per > 0.01) { p.zoom_blur = Math.max(p.zoom_blur || 0, Math.min(0.22, gain * per * 0.55)); p.zoom_center = [0.5, 0.5]; }
      const pr = Math.abs(m.pitch) / fps;                               // deg per frame
      if (pr > 1.5) p.defocus = Math.max(p.defocus || 0, Math.min(4, (pr - 1.5) * 0.8));
      p.motion_blur = 0;                                                // the rigid 2D motion blur does not apply in 3D
    },
    dispose() {},
  };
}
