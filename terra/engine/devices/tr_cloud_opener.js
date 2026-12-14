// #10 tr_cloud_opener (camtext) — descend through a cloud bank onto the finished map (T1, ref 0.00-0.93, stills
// camera_cloud_opener_t0.00 / _dissolve_t0.50). Measured: 0-0.33 s a bank of puffy cumulus covers ~85 % of the frame
// (tops #F4F6F8, undersides #B9C3CF) and scales ~x1.2 opaque (the camera descends); 0.33-0.57 s translucent + blur
// 10-20 px while still growing; 0.57-0.77 s a flat white haze 60 % -> 15 % with soft cloud shapes at the borders; the
// fills/labels come up from pale to full by 0.93 s (= the haze leaving); the map itself is static (camera.js: cut + idle
// drift from 0.93 s). Built from the library's rimless cumulus cutouts (assets/icons/cut/white_cloud.png, flipped /
// scaled, 11 billboards at seeded depths -> parallax while the camera dollies 54 % toward the map, easeInQuad).
// Drawn on the overlay canvas in late() so it also veils labels/HUD that are already there. dur scales every phase
// (dur 0.5 = the short "cloud wipe" between distant places).
// beat: {t, device:'tr_cloud_opener', to:{lon,lat,span_km,roll}, dur:0.93, clouds:11, haze:0.6, cloud:'white_cloud',
//        sfx:'air', db:-2}
import { canvas, cached, seg } from '../lib/textkit.js';

export async function create(beat, ctx) {
  const K = (beat.dur ?? 0.93) / 0.93, T = beat.t, n = beat.clouds ?? 9, r = ctx.rnd;
  const im = await ctx.assets.image(`~/Desktop/Frontier/terra/assets/icons/cut/${beat.cloud || 'white_cloud'}.png`);
  // bank layout: a ring of big clouds round the centre + a few in the middle, covering ~85 % (x 0-95 %, y 5-85 %)
  const C = [];
  for (let i = 0; i < n; i++) {
    const a = i / n * Math.PI * 2 + r.range(-0.3, 0.3), ring = i < 2 ? r.range(0.0, 0.12) : r.range(0.22, 0.36);
    C.push({ x: 920 + Math.cos(a) * ring * 2150, y: 450 + Math.sin(a) * ring * 560, w: r.range(1050, 1400) * (i < 2 ? 1.15 : 1),
      z: r.range(0.82, 1.25), flip: r() < 0.5, rot: r.range(-8, 8), tint: r.range(0.94, 1.0) });
  }
  C.sort((p, q) => q.z - p.z);                                            // far first
  const tinted = cached('CLOUDT', () => {                                  // lift the cutout toward the ref's brighter tops
    // the library cumulus is a glossy game icon (golden key light, busy lobes); the ref bank is soft, near-white with
    // light blue-grey creases -> desaturate, lift, lower the contrast and soften before use
    const p = 12, c = canvas(im.width + 2 * p, im.height + 2 * p), g = c.getContext('2d');
    g.filter = 'saturate(0.35) brightness(1.22) contrast(0.9) blur(2.5px)'; g.drawImage(im, p, p); g.filter = 'none';
    g.globalCompositeOperation = 'source-atop'; const gr = g.createLinearGradient(0, 0, 0, c.height);
    gr.addColorStop(0, 'rgba(246,248,251,0.30)'); gr.addColorStop(0.7, 'rgba(225,230,236,0.10)'); gr.addColorStop(1, 'rgba(190,200,212,0.20)'); g.fillStyle = gr; g.fillRect(0, 0, c.width, c.height);
    return c;
  });
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'air', T, beat.db ?? -2);
  return {
    update() {},
    late(t) {
      const tau = (t - T) / K; if (tau < 0 || tau > 0.94) return;
      const g = ctx.overlay2d, d = 0.54 * Math.pow(Math.min(tau, 0.75) / 0.6, 2);         // dolly toward the map, easeInQuad
      const ca = 1 - 0.62 * seg(tau, 0.3, 0.5) - 0.38 * seg(tau, 0.5, 0.88), blur = 18 * seg(tau, 0.33, 0.57);
      if (ca > 0.005) {
        g.save();
        if (blur > 0.5) g.filter = `blur(${(blur * ctx.pxScale).toFixed(1)}px)`;
        for (const c of C) {
          const s = c.z / Math.max(0.05, c.z - d), x = 960 + (c.x - 960) * s, y = 540 + (c.y - 540) * s, w = c.w * s, h = w * im.height / im.width;
          g.globalAlpha = ca * c.tint; g.save(); g.translate(x, y); g.rotate(c.rot * Math.PI / 180); if (c.flip) g.scale(-1, 1);
          g.drawImage(tinted, -w / 2, -h / 2, w, h); g.restore();
        }
        g.restore();
      }
      // flat white haze: 0.6 -> 0 over 0.55-0.9 (easeOutQuad) with brighter soft edges (the last cloud shapes)
      const hz = (beat.haze ?? 0.34) * (tau < 0.5 ? seg(tau, 0.3, 0.5) : 1 - (1 - Math.pow(1 - seg(tau, 0.5, 0.93), 2)));
      if (hz > 0.003) {
        g.save(); const gr = g.createRadialGradient(960, 540, 300, 960, 540, 1150);
        gr.addColorStop(0, `rgba(246,248,251,${hz * 0.85})`); gr.addColorStop(1, `rgba(246,248,251,${Math.min(1, hz * 1.25)})`);
        g.fillStyle = gr; g.fillRect(0, 0, 1920, 1080); g.restore();
      }
    },
    dispose() {},
  };
}
