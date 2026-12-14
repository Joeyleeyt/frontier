// 'cam_big_pullback' (camtext): motion in engine/camera.js (MOVES.cam_big_pullback); this module logs the WHOOSH that leads the move by 0.15 s.
export function create(beat, ctx) {
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'whoosh', beat.t - 0.15, beat.db ?? -8);
  return { update() {}, dispose() {} };
}
