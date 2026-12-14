// device 'anchor_pin' (builder: final) — an invisible map pin that other chars devices can ride
// (`"at": {"id": "<pin id>", "dx": 0, "dy": -60}`): characters, stickers, rings, sparkles. The pin reports ok:false
// outside [t, until) -> anything riding it disappears on that exact frame (a hard cut, e.g. the historic overlay cleared
// on the flash-wash frame, DEVICE_LIBRARY #14), which the 4-frame character fade cannot do.
// beat: {t, device:'anchor_pin', id (required), at:{lon, lat, h?}, until:null (s), from_t:null (s; default always on)}.
import { REG } from '../lib/sticker.js';

export function create(beat, ctx) {
  const at = Array.isArray(beat.at) ? { lon: beat.at[0], lat: beat.at[1] } : beat.at, until = beat.until ?? Infinity;
  const pos = t => {
    const q = ctx.project(at.lon, at.lat, at.h || 0), on = t < until && (beat.from_t == null || t >= beat.from_t);
    return { x: q.x, y: q.y, ok: q.visible && on };
  };
  if (beat.id) REG.set(beat.id, { pos, top: pos });
  return { update() {}, dispose() { if (beat.id && REG.get(beat.id) && REG.get(beat.id).pos === pos) REG.delete(beat.id); } };
}
