// device 'icon_slam' = DEVICE_LIBRARY alias of 'sticker' with entry 'slam' (fields: README_chars.md, section sticker).
// ring aliases from ENGINE_REQUIREMENTS §8: 'winner' -> winner glow, 'red_shock' -> shock_red.
import { create as sticker } from './sticker.js';
export function create(beat, ctx) {
  const b = Object.assign({ entry: 'slam' }, beat);
  if (b.ring === 'winner') { b.winner = true; delete b.ring; }
  if (b.ring === 'red_shock') b.ring = 'slam' === 'slam' ? ['shock_red', 'dashes'] : 'shock_red';
  return sticker(b, ctx);
}
