/* LUMEN actors.js — A1 actor rig, A2 system character, A8 human (no likeness). §3.3. Species come from the genome:
 * {shape: pill|ring|hex|square, eye: pill|slit|ring|lamp, steam: pixels|sparks|none}. Idle life is seeded (L5). */
(function () {
  const L = window.LUMEN, G = L.G, A = (L.A = {});
  A.shapePath = (shape, w, h) => (c) => {
    if (shape === "ring" || shape === "circle") c.arc(0, 0, w / 2, 0, 7);
    else if (shape === "hex") { for (let i = 0; i < 6; i++) { const a = Math.PI / 6 + i * Math.PI / 3; c[i ? "lineTo" : "moveTo"](Math.cos(a) * w / 2, Math.sin(a) * h / 2); } c.closePath(); }
    else if (shape === "square") G.rr(c, -w / 2, -h / 2, w, h, Math.min(w, h) * 0.14);
    else G.rr(c, -w / 2, -h / 2, w, h, Math.min(w, h) * 0.45);
  };
  // A1 ACTOR. o: {s (width), shape, c:[c1,c2], eye, mood: calm|focus|sly, tint, tintK, rim:[k,c]|null, seed, t, steam, look:[dx,dy]}
  A.actor = (ctx, o) => {
    const t = o.t || 0, s = o.s || 140, h = s * (o.shape === "ring" ? 1 : 1.12), R = L.rng(o.seed || 1);
    const ph = R() * 6.28, bob = Math.sin(t * 2.6 + ph) * s * 0.05, c1 = L.mix(o.c[0], o.tint || o.c[0], o.tintK || 0),
      c2 = L.mix(o.c[1], o.tint ? L.shade(o.tint, -0.4) : o.c[1], o.tintK || 0);
    G.floor(ctx, 0, h * 0.72, s * 1.1, c1, 0.55);
    ctx.save(); ctx.translate(0, bob - h * 0.1); ctx.rotate((o.tilt || 0) * Math.PI / 180);
    const path = A.shapePath(o.shape || "pill", s, h);
    if (o.rim) G.rim(ctx, path, s, o.rim[0], o.rim[1], 0.05);
    ctx.save(); ctx.translate(s * 0.05, s * 0.07); ctx.fillStyle = L.shade(c2, -0.45); ctx.beginPath(); path(ctx); ctx.fill(); ctx.restore();
    ctx.fillStyle = G.grad(ctx, -s / 2, -h / 2, s / 2, h / 2, c1, c2); ctx.beginPath(); path(ctx); ctx.fill();
    ctx.save(); ctx.beginPath(); path(ctx); ctx.clip(); ctx.fillStyle = L.rgba("#ffffff", 0.18);
    ctx.fillRect(-s / 2, -h / 2, s * 0.22, h); ctx.restore();
    // eye-hole ~45 % of the body width + white pill pupil with glow; saccade every 0.6-1.0 s, blink 2 f every 3-6 s
    const ew = s * 0.45, sac = Math.floor(t / 0.8 + ph), Rs = L.rng((o.seed || 1) * 31 + sac);
    const lx = (o.look ? o.look[0] : (Rs() - 0.5)) * ew * 0.18, ly = (o.look ? o.look[1] : (Rs() - 0.5)) * ew * 0.1;
    const blinkT = (t + ph * 2) % (3 + ((o.seed || 1) % 3)), blink = blinkT < 2 / 30 ? 0.3 : 1;
    ctx.fillStyle = L.shade(c2, -0.75); ctx.beginPath(); ctx.ellipse(0, -h * 0.05, ew / 2, ew * 0.42, 0, 0, 7); ctx.fill();
    const pw = o.mood === "focus" ? ew * 0.12 : ew * 0.24, ph2 = (o.mood === "sly" ? ew * 0.16 : ew * 0.42) * blink;
    G.glow(ctx, lx, -h * 0.05 + ly, ew * 0.55, o.eyeGlow || "#9FE8E0", 0.6, true);
    ctx.fillStyle = "#FFFFFF"; ctx.beginPath(); G.rr(ctx, lx - pw / 2, -h * 0.05 + ly - ph2 / 2, pw, ph2, pw / 2); ctx.fill();
    ctx.restore();
    if (o.steam !== "none") G.particles(ctx, o.steam === "sparks" ? "ember" : "steam", [-s * 0.4, -h * 1.3, s * 0.8, h * 0.7], 4, [c1, L.shade(c1, 0.3)], t, o.seed || 1, 0.8);
  };
  // A2 SYSTEM CHARACTER: dark body + inner glow, neon rim, face slit; state idle|open|gold|red; beam to [bx,by]
  A.system = (ctx, o) => {
    const s = o.s || 360, t = o.t || 0, st = o.state || "idle", open = L.clamp(o.open || 0);
    const rimC = st === "red" ? (o.hot || "#E8402A") : st === "gold" ? (o.gold || "#F2B33D") : (o.rimC || "#4FE3B0");
    const path = (c) => { c.moveTo(-s * 0.5, s * 0.42); c.lineTo(-s * 0.42, -s * 0.18); c.quadraticCurveTo(0, -s * 0.72, s * 0.42, -s * 0.18);
      c.lineTo(s * 0.5, s * 0.42); c.closePath(); };                       // a bell/dome silhouette
    G.floor(ctx, 0, s * 0.55, s * 1.4, rimC, 0.5);
    ctx.save(); ctx.translate(0, Math.sin(t * 1.4) * 5);
    ctx.fillStyle = rimC; ctx.save(); ctx.scale(1.035, 1.03); ctx.beginPath(); path(ctx); ctx.fill(); ctx.restore();
    G.glow(ctx, 0, -s * 0.05, s * 0.75, rimC, 0.35, true);
    ctx.fillStyle = G.grad(ctx, 0, -s * 0.6, 0, s * 0.5, o.body ? o.body[0] : "#0B1E26", o.body ? o.body[1] : "#03090C");
    ctx.beginPath(); path(ctx); ctx.fill();
    const sh = L.lerp(s * 0.03, s * 0.12, open), sw = s * 0.46;            // the slit: snaps open to a white pill in 3 f
    ctx.fillStyle = open > 0.5 ? "#FFFFFF" : rimC; ctx.beginPath(); G.rr(ctx, -sw / 2, -s * 0.08 - sh / 2, sw, sh, sh / 2); ctx.fill();
    G.glow(ctx, 0, -s * 0.08, sw * 0.7, rimC, 0.5 + 0.5 * open, true);
    ctx.restore();
    if (o.beam && o.beamA > 0) G.beam(ctx, 0, -s * 0.08, o.beam[0], o.beam[1], o.beamW || 160, rimC, o.beamA, t);
  };
  // A8 HUMAN: round head, one hair mass, 2-tone clothes, stick limbs, floor shadow — never a likeness
  A.human = (ctx, o) => {
    const s = o.s || 120, c = o.c || ["#E9C46A", "#B5892F"];
    G.oval(ctx, 0, s * 0.02, s * 0.35, s * 0.06, "#000000", 0.5);
    ctx.strokeStyle = L.shade(c[1], -0.4); ctx.lineWidth = s * 0.07; ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(-s * 0.1, -s * 0.35); ctx.lineTo(-s * 0.12, 0); ctx.moveTo(s * 0.1, -s * 0.35); ctx.lineTo(s * 0.12, 0); ctx.stroke();
    ctx.fillStyle = G.grad(ctx, -s * 0.2, -s * 0.8, s * 0.2, -s * 0.3, c[0], c[1]); ctx.beginPath(); G.rr(ctx, -s * 0.2, -s * 0.8, s * 0.4, s * 0.5, s * 0.12); ctx.fill();
    ctx.fillStyle = o.skin || "#E8B98F"; ctx.beginPath(); ctx.arc(0, -s * 0.95, s * 0.16, 0, 7); ctx.fill();
    ctx.fillStyle = o.hair || "#2B2018"; ctx.beginPath(); ctx.arc(0, -s * 1.0, s * 0.16, Math.PI, 0); ctx.fill();
  };
})();
