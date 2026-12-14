// #02 cam_reposition (camtext): the motion is in engine/camera.js (MOVES.cam_reposition: zoom softOutQuad 50 % at 0.33,
// pan/roll settle on an outQuart tail). This module logs the sound: short WHOOSH only when the move is big (> x1.5 zoom
// or > 0.4 frame widths of pan), starting 0.15 s before the motion (STYLE_BIBLE 15 sync law).
export function create(beat, ctx) {
  const i = ctx.rig.shots.findIndex(e => e.type === beat.device && Math.abs(e.t - beat.t) < 1e-6);
  if (i >= 0 && beat.sfx !== false) {
    const a = ctx.rig.start[i], b = ctx.rig.targets[i], z = Math.abs(Math.log(a.span_km / b.span_km));
    const pa = ctx.rig.project(b.lon, b.lat, a), pan = Math.hypot(pa.x - 960, pa.y - 540) / 1920;
    if (beat.sfx || z > Math.log(1.5) || pan > 0.4) ctx.sfx(beat.sfx || 'whoosh', beat.t - 0.15, beat.db ?? -10);
  }
  return { update() {}, dispose() {} };
}
