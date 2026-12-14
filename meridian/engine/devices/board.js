// board — the sepia old-map "table" for a stack of photos (seg0 B4): same paper, coasts and compass as the chapter card,
// no plate. Photos placed on it use z >= 151 and anim 'slide-left'/'slide-right' with wobble.
// beat: {t, device:'board', dur}
export const z = 150;
export function create(b, ctx) {
  const ground = ctx.images.chapter_ground, coast = ctx.images.chapter_coast, compass = ctx.images.compass;
  const dur = b.dur ?? 9.6;
  return {
    draw(g, t) {
      if (t < b.t || t >= b.t + dur) return;
      const lt = t - b.t;
      if (ground) g.drawImage(ground, 0, 0, 1920, 1080); else { g.fillStyle = '#4a3b2a'; g.fillRect(0, 0, 1920, 1080); }
      if (coast) { g.globalAlpha = 0.85; g.drawImage(coast, -300 + 20 * lt, 0, coast.width, 1080); g.globalAlpha = 1; }
      if (compass) { g.save(); g.globalAlpha = 0.85; g.translate(173, 900); g.rotate(Math.sin(lt * 0.8) * 0.2); g.drawImage(compass, -80, -80, 160, 160); g.restore(); }
    },
  };
}
