// device 'skinwipe': the time-travel ring wipe between skins (ref 13.40-15.5 s, measured at 30 fps; camera.md T4,
// STYLE_BIBLE 2d). Going colour -> sepia:
//   - an orange ring #E69443 (20 px stroke + soft glow) grows from the subject: r/h = 0.043 + 1.77 tau^1.62
//     (tau = s since start; reaches the far corner at `dur`), constant opacity;
//   - the whole colour map desaturates to a grey midpoint first (tau 0.15 -> 0.47 of 0.67 s), sepia arrives INSIDE the
//     ring (trailing the front, soft edge 0.35 r) — never a direct blue->khaki mix; warm:1 fades in the uSWarm variant;
//   - static scanlines (double white hairlines every 70 px, ~13 %) from 0.2 s before the ring to ~1.9 s after.
// Going sepia -> colour the same ring runs without the grey phase (the film itself uses the flash-wash there).
// beat: {t, device:'skinwipe', to:'sepia'|'colour', from:null, at:{lon,lat} | center:[x,y] (logical px), dur:0.67,
//        ring:'#e69443' | false, ring_px:20, ring_alpha:1, soft:null (px, default 0.35 r), grey:true, warm:null (0..1),
//        scanlines:true | false | {from:-0.2, to:1.9, alpha:0.13, pitch:70}}
export function create(beat, ctx) {
  const sk = v => (v === 'sepia' ? 1 : v === 'colour' || v === 'color' ? 0 : +v || 0);
  const dur = beat.dur ?? 0.67, to = sk(beat.to ?? 'sepia');
  const k = dur / 0.67;                                    // all phase times scale with the ring duration
  const grey = beat.grey ?? (to === 1);
  const sl = beat.scanlines === false ? null : Object.assign({ from: -0.2, to: 1.9, alpha: 0.13, pitch: 70 }, typeof beat.scanlines === 'object' ? beat.scanlines : {});
  const seg = ctx.util.seg, ss = ctx.util.smoothstep;
  ctx.sfx(beat.sfx || 'whoosh', beat.t, beat.db ?? -6);
  return {
    update(t) {
      const tau = t - beat.t;
      if (sl && tau >= sl.from * k && tau <= sl.to * k + 0.15) {           // scanlines (screen space, static)
        const a = sl.alpha * seg(tau, sl.from * k, sl.from * k + 0.1) * (1 - seg(tau, sl.to * k, sl.to * k + 0.15));
        const g = ctx.overlay2d; g.save(); g.fillStyle = `rgba(255,255,255,${a.toFixed(4)})`;
        for (let y = sl.pitch * 0.55; y < 1080; y += sl.pitch) { g.fillRect(0, y, 1920, 1.5); g.fillRect(0, y + 3, 1920, 1.5); }
        g.restore();
      }
      if (tau < 0) return;
      const from = beat.from != null ? sk(beat.from) : ctx.map.uniforms.uSkin.value;   // world skin or an earlier wipe's result
      // measured (ocean outside the ring): colour 13.70, grey-blue 14.00, neutral grey 14.07, sepia once the ring passed
      const outP = ss(0.60 * k, 0.80 * k, tau), inP = ss(0.20 * k, 0.55 * k, tau);
      ctx.map.setSkin(from + (to - from) * outP, from + (to - from) * inP);
      if (grey) ctx.map.setSkinGrey(ss(0.15 * k, 0.47 * k, tau) * (1 - outP));
      if (beat.warm != null) ctx.map.setLook({ uSWarm: beat.warm * ss(0.2 * k, 0.8 * k, tau) });   // '1700 ledger' warm parchment
      if (tau > dur + 0.05) return;                                          // ring is off frame
      const c = beat.at ? ctx.project(beat.at.lon, beat.at.lat) : { x: (beat.center || [998, 670])[0], y: (beat.center || [998, 670])[1] };
      const far = Math.max(...[[0, 0], [1920, 0], [0, 1080], [1920, 1080]].map(([x, y]) => Math.hypot(x - c.x, y - c.y))) + 40;
      const r = 0.043 * 1080 + (far - 0.043 * 1080) * Math.pow(Math.min(1, tau / dur), 1.62);
      ctx.map.setWipe(c.x, c.y, r, beat.soft ?? Math.max(4, 0.35 * r), beat.ring === false ? null : (beat.ring || '#e69443'),
        beat.ring_px ?? 20, beat.ring_alpha ?? 1);
    },
    dispose() {},
  };
}
