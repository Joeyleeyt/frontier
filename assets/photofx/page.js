/* PHOTO FX — the two scenes it draws in Chromium.

   SCENE.type "spotlight": a real photograph. The camera pushes in on the subject while the rest of the
   picture darkens, loses its colour and blurs; the subject, cut out, stays sharp and grows a little.
   SCENE.type "objects": real things cut out of their photos, flying in over a blurred ground with a
   soft shadow under each — rise and settle, drop and wobble, slide in from a side, or pop.

   Every frame is a screenshot taken at time t, in any order: everything below is computed from t alone. */
(function () {
  const S = window.SCENE;
  const FW = 1920, FH = 1080;
  const cl = (x, a, b) => Math.max(a, Math.min(b, x));
  const seg = (t, s, d) => cl((t - s) / Math.max(1e-6, d), 0, 1);
  const lerp = (a, b, p) => a + (b - a) * p;
  const eOut = p => 1 - Math.pow(1 - p, 3);
  const eInOut = p => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2);
  const eBack = p => { const c1 = 1.9, c3 = c1 + 1; return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2); };
  // a damped spring from 0 to 1: f = how many swings a second, z = how quickly they die (0..1)
  function spring(t, f, z) {
    if (t <= 0) return 0;
    const w = 2 * Math.PI * f, wd = w * Math.sqrt(1 - z * z);
    return 1 - Math.exp(-z * w * t) * (Math.cos(wd * t) + (z * w / wd) * Math.sin(wd * t));
  }

  const root = document.getElementById('stage');
  const waits = [];
  function el(tag, cls, parent) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    (parent || root).appendChild(e);
    return e;
  }
  function pic(src, cls, parent, w, h) {
    const i = el('img', cls, parent);
    waits.push(new Promise(res => { i.onload = i.onerror = res; }));
    i.src = src;
    if (w) { i.style.width = w + 'px'; i.style.height = h + 'px'; }
    return i;
  }
  const show = (e, on) => { const v = on ? 'visible' : 'hidden'; if (e.style.visibility !== v) e.style.visibility = v; };
  let frame = () => {};

  if (S.type === 'spotlight') {
    // two cameras with the same move: the picture, then the vignette, then the subject above both —
    // so the darkening at the edges never touches the subject
    const cam = el('div', 'cam');
    const plate = pic(S.plate, 'layer', cam, S.cw, S.ch);
    const dim = pic(S.dim, 'layer', cam, S.cw, S.ch);
    const soft = pic(S.soft, 'layer', cam, S.cw, S.ch);
    const vig = el('div', 'vig');
    const cam2 = el('div', 'cam');
    let subj = null;
    if (S.subj) {
      subj = pic(S.subj, 'layer', cam2, S.cw, S.ch);
      subj.style.transformOrigin = `${S.anchor[0]}px ${S.anchor[1]}px`;
    }
    frame = t => {
      const D = S.duration, hit = S.hit;
      // a slow push from the first frame, then the real move toward the subject
      const move = eInOut(seg(t, 0.1, D - 0.1));
      const z = 1 + S.creep * seg(t, 0, D) + (S.zoom - 1 - S.creep) * move;
      const s = (FW / S.cw) * z;
      const pan = eInOut(seg(t, 0, D * 0.85));
      const hw = FW / (2 * s), hh = FH / (2 * s);
      const cx = cl(lerp(S.cw / 2, S.focus[0], pan), hw, S.cw - hw);
      const cy = cl(lerp(S.ch / 2, S.focus[1], pan), hh, S.ch - hh);
      cam.style.transform = cam2.style.transform =
        `translate(${FW / 2}px,${FH / 2}px) scale(${s}) translate(${-cx}px,${-cy}px)`;
      const d = eInOut(seg(t, hit - 0.35, 1.1));
      const f = eInOut(seg(t, hit + 0.45, 1.6));
      dim.style.opacity = d;
      soft.style.opacity = f;
      // a layer fully covered by an opaque one above it is not drawn at all (without a cutout the
      // darker layers carry an oval of light, so the sharp picture must stay underneath)
      show(plate, !S.opaque || d < 0.999);
      show(dim, d > 0.001 && f < 0.999);
      show(soft, f > 0.001);
      if (subj) subj.style.transform = `scale(${lerp(1, S.pop, eOut(seg(t, hit - 0.2, 2.4)))})`;
      vig.style.opacity = S.vignette * d;
    };
  }

  if (S.type === 'objects') {
    const ground = el('div', 'ground');
    const bg = pic(S.bg, 'bg', ground, FW, FH);
    const world = el('div', 'world');
    const rows = S.items.map((it, i) => ({
      it,
      sh: pic(it.shadow, 'thing', world, it.sw, it.sh),
      im: pic(it.src, 'thing', world, it.w, it.h),
      phase: 0.9 + i * 1.7,
    }));
    for (const r of rows) r.im.style.transformOrigin = r.it.enter === 'drop' ? '50% 100%' : '50% 50%';
    let label = null;
    if (S.label && S.label.text) {
      label = el('div', 'label', root);
      label.textContent = S.label.text;
      label.style.left = S.label.x + 'px';
      label.style.top = S.label.y + 'px';
    }

    // where a thing is `u` seconds after it starts to enter: {x, y, rot, sc, lift}; lift 0 = at rest
    function move(it, u, phase) {
      let x = it.x, y = it.y, rot = 0, sc = 1, lift = 0;
      if (it.enter === 'drop') {
        const fall = 0.4;
        if (u < fall) {
          const p = u / fall;
          y = lerp(-it.h * 0.75, it.y, p * p);
          rot = it.rot * (1 - 0.35 * p);
          lift = 1 - p * p;
        } else {
          const v = u - fall;
          const hop = Math.abs(Math.sin(v * 9.0)) * Math.exp(-v * 7.0);
          y = it.y - hop * it.h * 0.07;
          rot = it.rot * 0.65 * Math.exp(-v * 3.4) * Math.cos(v * 12.5);
          lift = hop * 0.35;
        }
      } else if (it.enter === 'pop') {
        const p = seg(u, 0, 0.5);
        sc = Math.max(0.001, eBack(p));
        rot = it.rot * (1 - eOut(p));
        lift = 1 - p;
      } else {
        const k = spring(u, 1.05, 0.6);
        const r = spring(u, 0.85, 0.45);
        if (it.enter === 'left' || it.enter === 'right') {
          const from = it.enter === 'left' ? -it.w * 0.7 : FW + it.w * 0.7;
          x = lerp(from, it.x, k);
          y = it.y + (1 - k) * it.h * 0.12;
        } else {
          y = lerp(FH + it.h * 0.65, it.y, k);
        }
        rot = it.rot * (1 - r);
        sc = lerp(0.9, 1, cl(k, 0, 1.3));
        lift = cl(1 - k, 0, 1);
      }
      // once it has settled, it keeps breathing a little
      const idle = seg(u, 0.9, 0.9);
      y += idle * it.h * 0.006 * Math.sin(u * 2 * Math.PI / 3.3 + phase);
      rot += idle * 0.6 * Math.sin(u * 2 * Math.PI / 4.4 + phase);
      return { x, y, rot, sc, lift };
    }

    frame = t => {
      const D = S.duration;
      bg.style.transform = `scale(${lerp(1.12, 1.02, eOut(seg(t, 0, D)))})`;
      world.style.transform = `scale(${lerp(1.0, 1.045, eInOut(seg(t, 0, D)))})`;
      for (const r of rows) {
        const it = r.it, u = t - it.at;
        const on = u > 0;
        show(r.im, on);
        show(r.sh, on);
        if (!on) continue;
        const m = move(it, u, r.phase);
        r.im.style.transform = `translate(${m.x - it.w / 2}px,${m.y - it.h / 2}px) rotate(${m.rot}deg) scale(${m.sc})`;
        const lift = cl(m.lift, 0, 1);
        const sx = m.x + it.dx * (1 + 1.5 * lift), sy = m.y + it.dy + lift * it.h * 0.25;
        r.sh.style.transform = `translate(${sx - it.sw / 2}px,${sy - it.sh / 2}px) rotate(${m.rot}deg) scale(${m.sc * (1 + 0.3 * lift)})`;
        r.sh.style.opacity = S.shadow * (1 - 0.75 * lift);
      }
      if (label) {
        const p = eOut(seg(t, S.label.at, 0.45));
        label.style.clipPath = `inset(0 ${100 - 100 * p}% 0 0)`;
        show(label, p > 0);
      }
    };
  }

  if (S.type === 'strip') {
    // A strip of 35 mm film lying across the frame: the photo in the middle frame, its neighbours either side,
    // sprocket holes above and below, the edge print between them. The camera lands on the first photo with a
    // quick zoom-out (under a second, fast then soft) and a light leak; on every change the strip slides one
    // frame while the camera punches in and out again, another leak flashes and a click lands (strip_marks).
    // The whole scene moves at a low frame rate — the flicker of a projector — except the leaks.
    const FPS = S.fps || 15;
    const q = t => Math.floor(t * FPS + 1e-6) / FPS;
    const FRW = 1180, FRH = 787, GAP = 74, STEP = FRW + GAP, HOLE = 56, HOLEH = 40;
    const n = S.frames.length;
    const cam = el('div', 'cam');
    cam.style.transformOrigin = '0 0';
    const strip = el('div', '', cam);
    Object.assign(strip.style, { position: 'absolute', left: (-2 * STEP) + 'px', top: ((FH - FRH) / 2 - 150) + 'px', height: (FRH + 300) + 'px', width: (STEP * (n + 4)) + 'px', background: '#050505' });
    const x0 = (FW - FRW) / 2 + 2 * STEP;                    // the first photo's frame, centred on screen at slide 0
    // two blank exposures either side of the photos: a strip is never only three frames long
    for (let k = -2; k < n + 2; k++) {
      const fx = x0 + k * STEP, fy = 150;
      const f = el('div', '', strip);
      Object.assign(f.style, { position: 'absolute', left: fx + 'px', top: fy + 'px', width: FRW + 'px', height: FRH + 'px', background: '#111214', overflow: 'hidden' });
      if (k >= 0 && k < n) {
        const im = pic(S.frames[k], '', f, FRW, FRH);
        Object.assign(im.style, { position: 'absolute', left: '0', top: '0', filter: 'contrast(1.02) brightness(.98)' });
      } else {
        f.style.background = 'linear-gradient(135deg,#17181a 0%,#0e0f10 60%,#131416 100%)';
      }
      // the frame number under it and the edge print above, like a real contact print
      const num = S.start + k, sub = k % 2 ? 'A' : '';
      const lab = el('div', '', strip);
      lab.textContent = `${num}${sub}`;
      Object.assign(lab.style, { position: 'absolute', left: (fx + FRW - 8) + 'px', top: (fy + FRH + 62) + 'px', font: '600 26px "Inter", Arial, sans-serif', color: 'rgba(230,224,210,.78)', letterSpacing: '.08em', transform: 'translateX(-100%)' });
      const code = el('div', '', strip);
      code.textContent = k % 2 === 0 ? S.code : `${S.code.split(' ')[0]}  SAFETY  FILM`;
      Object.assign(code.style, { position: 'absolute', left: (fx + 26) + 'px', top: (fy - 96) + 'px', font: '700 26px "Inter", Arial, sans-serif', color: 'rgba(232,226,212,.82)', letterSpacing: '.12em' });
      const arrow = el('div', '', strip);
      arrow.textContent = '▶';
      Object.assign(arrow.style, { position: 'absolute', left: (fx + FRW / 2 - 8) + 'px', top: (fy + FRH + 64) + 'px', font: '22px Arial, sans-serif', color: 'rgba(230,224,210,.7)' });
    }
    // sprocket holes: a row above and below, evenly along the strip
    for (let x = 20; x < STEP * (n + 4); x += 96) {
      for (const y of [150 - HOLEH - 22, 150 + FRH + 22]) {
        const h = el('div', '', strip);
        Object.assign(h.style, { position: 'absolute', left: x + 'px', top: y + 'px', width: HOLE + 'px', height: HOLEH + 'px', borderRadius: '9px', background: '#1b1c1e', boxShadow: 'inset 0 0 0 2px #000, inset 0 2px 6px rgba(255,255,255,.06)' });
      }
    }
    // the light leak: a warm blob that flashes over the picture on every change (screen blend, black = nothing)
    const leak = el('div', 'layer');
    Object.assign(leak.style, { width: FW + 'px', height: FH + 'px', mixBlendMode: 'screen', pointerEvents: 'none', opacity: '0',
      background: 'radial-gradient(ellipse 60% 90% at 78% 30%, rgba(255,150,40,.95) 0%, rgba(255,70,20,.55) 35%, rgba(120,20,0,0) 70%), radial-gradient(ellipse 45% 70% at 12% 80%, rgba(255,200,90,.6) 0%, rgba(0,0,0,0) 60%)' });
    const vig = el('div', 'vig');
    vig.style.opacity = '0.55';
    const eOutQ = p => 1 - Math.pow(1 - p, 5);
    frame = tt => {
      const t = q(tt), D = S.duration;
      // which photo is on, and the slide toward it (an eased 0.42 s move of one frame width)
      let slide = 0, punch = 0, leakA = 0;
      for (let k = 1; k < n; k++) {
        const a = S.at[k];
        slide += eInOut(seg(t, a, 0.42));
        const u = tt - a;
        if (u >= 0) { punch = Math.max(punch, 0.16 * Math.sin(Math.PI * cl(u / 0.5, 0, 1)) * (1 - 0.35 * cl(u / 0.5, 0, 1))); leakA = Math.max(leakA, 0.85 * (1 - eOut(cl(u / 0.55, 0, 1)))); }
      }
      // the landing: from 1.55x down to 1.0 in 0.7 s, fast then soft — the first leak flashes with it
      const land = eOutQ(seg(t, 0, 0.7));
      leakA = Math.max(leakA, 0.8 * (1 - eOut(cl(tt / 0.6, 0, 1))));
      const drift = 1 + 0.05 * seg(t, 0, D) + 0.004 * Math.sin(t * 1.7);
      const z = (1.55 - 0.55 * land) * (1 + punch) * drift;
      const cx = FW / 2 + Math.sin(t * 0.9) * 6, cy = FH / 2 + Math.cos(t * 0.7) * 4;
      cam.style.transform = `translate(${cx}px,${cy}px) scale(${z}) translate(${-FW / 2 - slide * STEP}px,${-FH / 2}px)`;
      leak.style.opacity = leakA.toFixed(3);
      // out: the picture fades in its last third of a second
      cam.style.opacity = vig.style.opacity = (1 - seg(tt, D - 0.3, 0.3)).toFixed(3);
    };
  }

  if (S.type === 'matchcut') {
    // A run of real photographs of one person, cut fast: every face lands on the same spot of the screen at the
    // same size (the picture scaled and moved so its face box meets the target), a white flash and a shutter on
    // every cut, each photo pushing in a little while it is up, the last one held with a slow push and a fade.
    const T = S.face || { cx: 0.5, cy: 0.44, h: 0.36 };
    const tx = T.cx * FW, ty = T.cy * FH, th = T.h * FH;
    const cam = el('div', 'cam');
    const layers = S.photos.map(p => {
      const lay = el('div', 'layer', cam);
      Object.assign(lay.style, { width: FW + 'px', height: FH + 'px', overflow: 'hidden', visibility: 'hidden', transformOrigin: `${tx}px ${ty}px`, background: '#000' });
      const bx = (p.box[0] + p.box[2]) / 2 * p.w, by = (p.box[1] + p.box[3]) / 2 * p.h, bh = (p.box[3] - p.box[1]) * p.h;
      const sc = th / bh;
      // a tight portrait scaled to the face leaves the frame's edges empty: the same photo, blown up and blurred,
      // sits behind it so the frame is never black
      const cover = Math.max(FW / p.w, FH / p.h) * 1.15;
      if (p.w * sc < FW || p.h * sc < FH) {
        const bg = pic(p.src, '', lay, p.w * cover, p.h * cover);
        Object.assign(bg.style, { position: 'absolute', left: ((FW - p.w * cover) / 2) + 'px', top: ((FH - p.h * cover) / 2) + 'px', width: (p.w * cover) + 'px', height: (p.h * cover) + 'px', filter: 'blur(28px) brightness(.55) saturate(.8)' });
      }
      const im = pic(p.src, '', lay, p.w * sc, p.h * sc);
      Object.assign(im.style, { position: 'absolute', left: (tx - bx * sc) + 'px', top: (ty - by * sc) + 'px', width: (p.w * sc) + 'px', height: (p.h * sc) + 'px', boxShadow: '0 0 60px rgba(0,0,0,.6)' });
      return lay;
    });
    const flash = el('div', 'layer');
    Object.assign(flash.style, { width: FW + 'px', height: FH + 'px', background: '#fff', opacity: '0', pointerEvents: 'none' });
    const vig = el('div', 'vig');
    // the landmark run (S.mode "landmark") has no flash, no vignette and ends on a hard cut (measured on STRATA's reference)
    const vigA = S.vignette != null ? +S.vignette : 0.5, flashA = S.flash === false ? 0 : 0.92;
    const fadeOut = S.fade_out != null ? +S.fade_out : 0.3;
    vig.style.opacity = String(vigA);
    const n = S.photos.length;
    frame = t => {
      const D = S.duration;
      let k = -1;
      for (let i = 0; i < n; i++) if (t >= S.at[i]) k = i;
      let fl = 0;
      layers.forEach((lay, i) => {
        const on = i === k;
        show(lay, on);
        if (on) {
          const since = t - S.at[i], last = i === n - 1;
          const hold = last ? Math.max(0.6, D - S.at[i]) : (S.at[i + 1] - S.at[i]);
          const push = last ? 1.0 + 0.07 * eOut(seg(since, 0, hold)) : 1.0 + 0.045 * (since / hold);
          lay.style.transform = `scale(${push})`;
          fl = Math.max(fl, flashA * (1 - eOut(seg(since, 0, 0.13))));   // the white flash of the cut
        }
      });
      if (k < 0) fl = 0;
      flash.style.opacity = fl.toFixed(3);
      const op = k < 0 ? 0 : (fadeOut > 0 ? 1 - seg(t, D - fadeOut, fadeOut) : 1);
      cam.style.opacity = op.toFixed(3);
      vig.style.opacity = (S.vignette != null ? vigA * op : op).toFixed(3);   // unchanged for the face run
    };
  }

  if (S.type === 'textcut') {
    // The text match cut: the words that hit, one line per hard cut, every line snapping onto the same spot of the
    // screen while the real photo behind it changes; a white flash on the cut, a chroma split that snaps shut, a
    // slow push on every picture, the last line held.
    const cam = el('div', 'cam');
    const layers = S.photos.map(p => {
      const lay = el('div', 'layer', cam);
      Object.assign(lay.style, { width: FW + 'px', height: FH + 'px', overflow: 'hidden', visibility: 'hidden', transformOrigin: '50% 50%', background: '#000' });
      const cover = Math.max(FW / p.w, FH / p.h);
      const im = pic(p.src, '', lay, p.w * cover, p.h * cover);
      Object.assign(im.style, { position: 'absolute', left: ((FW - p.w * cover) / 2) + 'px', top: ((FH - p.h * cover) / 2) + 'px', width: (p.w * cover) + 'px', height: (p.h * cover) + 'px', filter: 'brightness(.62) saturate(.85)' });
      return lay;
    });
    const shade = el('div', 'layer');
    Object.assign(shade.style, { width: FW + 'px', height: FH + 'px', background: 'linear-gradient(90deg, rgba(0,0,0,.55) 0%, rgba(0,0,0,.25) 55%, rgba(0,0,0,.05) 100%)', pointerEvents: 'none' });
    const box = el('div', 'layer');
    Object.assign(box.style, { left: '132px', top: '0', height: FH + 'px', width: '1500px', display: 'flex', flexDirection: 'column', justifyContent: 'center', pointerEvents: 'none' });
    const rule = el('div', '', box);
    Object.assign(rule.style, { height: '5px', width: '0px', background: '#F26D21', marginBottom: '28px' });
    const wrap = el('div', '', box);
    Object.assign(wrap.style, { position: 'relative' });
    const mk = (color, blend) => { const d = el('div', '', wrap); Object.assign(d.style, { position: 'absolute', left: '0', top: '0', font: '900 150px "Inter Display", "Inter", Arial, sans-serif', letterSpacing: '-.015em', lineHeight: '1', textTransform: 'uppercase', whiteSpace: 'nowrap', color, mixBlendMode: blend || 'normal', textShadow: '0 4px 30px rgba(0,0,0,.6)' }); return d; };
    const gr = mk('rgba(255,40,40,.75)', 'screen'), gc = mk('rgba(40,220,255,.75)', 'screen'), txt = mk('#FFFFFF');
    txt.style.position = 'relative';
    const flash = el('div', 'layer');
    Object.assign(flash.style, { width: FW + 'px', height: FH + 'px', background: '#fff', opacity: '0', pointerEvents: 'none' });
    const vig = el('div', 'vig');
    vig.style.opacity = '0.45';
    const n = S.lines.length;
    frame = t => {
      const D = S.duration;
      let k = -1;
      for (let i = 0; i < n; i++) if (t >= S.at[i]) k = i;
      const since = k >= 0 ? t - S.at[k] : 0;
      layers.forEach((lay, i) => {
        const on = k >= 0 && i === (k % layers.length);
        show(lay, on);
        if (on) lay.style.transform = `scale(${1.0 + 0.05 * Math.min(1, since / (k === n - 1 ? Math.max(0.6, D - S.at[k]) : 0.8))})`;
      });
      const line = k >= 0 ? S.lines[k] : '';
      for (const d of [gr, gc, txt]) d.textContent = line;
      const size = line.length > 14 ? 96 : line.length > 9 ? 124 : 150;
      for (const d of [gr, gc, txt]) d.style.fontSize = size + 'px';
      const pop = 1 + 0.16 * (1 - eOut(seg(since, 0, 0.18)));          // the line lands: a quick settle from 1.16
      const g = 1 - eOut(seg(since, 0, 0.22));                          // the chroma split snapping shut
      txt.style.transform = `scale(${pop})`; txt.style.transformOrigin = '0 50%';
      gr.style.transform = `translate(${-14 * g}px, 0) scale(${pop})`; gc.style.transform = `translate(${14 * g}px, 0) scale(${pop})`;
      gr.style.transformOrigin = gc.style.transformOrigin = '0 50%';
      gr.style.opacity = gc.style.opacity = (g > 0.02 ? g : 0).toFixed(3);
      rule.style.width = (110 * eOut(seg(t, S.at[0] - 0.05, 0.4))) + 'px';
      box.style.opacity = k >= 0 ? '1' : '0';
      flash.style.opacity = (k >= 0 ? 0.85 * (1 - eOut(seg(since, 0, 0.12))) : 0).toFixed(3);
      cam.style.opacity = vig.style.opacity = shade.style.opacity = (k < 0 ? 0 : 1 - seg(t, D - 0.3, 0.3)).toFixed(3);
      box.style.opacity = (k < 0 ? 0 : 1 - seg(t, D - 0.3, 0.3)).toFixed(3);
    };
  }

  if (S.type === 'table' && S.look === 'file') {
    // DECLASSIFIED "file" look (the reference's way): prints on a mid-grey mottled backdrop; a dark caption label —
    // serif name, italic line under it — comes a second after each print; a print may carry a typed header on a black
    // strip, typed letter by letter; one print may stand beside 2-4 serif lines that appear one by one, the earlier
    // ones going grey. Everything below is computed from t.
    const st = document.createElement('style');
    st.textContent = `@font-face{font-family:'FileSerif';src:url(${S.serif});font-display:block}` +
      `@font-face{font-family:'FileSerifI';src:url(${S.serif_i});font-display:block}` +
      `@font-face{font-family:'FileType';src:url(${S.type_face});font-display:block}`;
    document.head.appendChild(st);
    if (document.fonts && document.fonts.load) {
      waits.push(document.fonts.load("40px FileSerif"), document.fonts.load("40px FileSerifI"), document.fonts.load("28px FileType"));
    }
    const cam = el('div', 'world');
    pic(S.ground, 'layer', cam, FW, FH);
    const ps = S.prints.map((b, i) => {
      const box = el('div', '', cam);
      const bw = b.w + 28, bh = b.h + 28;
      Object.assign(box.style, { position: 'absolute', left: (b.x - bw / 2) + 'px', top: (b.y - bh / 2) + 'px', width: bw + 'px', height: bh + 'px',
        background: '#F1EEE6', boxShadow: '0 24px 50px rgba(0,0,0,.55), 0 3px 8px rgba(0,0,0,.45)', visibility: 'hidden', transformOrigin: '50% 50%' });
      const im = pic(b.src, 'layer', box, b.w, b.h);
      Object.assign(im.style, { left: '14px', top: '14px', filter: 'grayscale(.25) saturate(.8) contrast(1.05)' });
      let lab = null, head = null, chars = [];
      if (b.name) {
        lab = el('div', '', box);
        Object.assign(lab.style, { position: 'absolute', left: '-18px', bottom: '-40px', padding: '9px 20px 10px', background: 'rgba(17,17,17,.94)',
          boxShadow: '0 8px 18px rgba(0,0,0,.45)', whiteSpace: 'nowrap', opacity: '0' });
        const nm = el('div', '', lab);
        Object.assign(nm.style, { font: "32px/1.08 'FileSerif',Georgia,serif", color: '#F2EEE6' });
        nm.textContent = b.name;
        if (b.sub) {
          const sb = el('div', '', lab);
          Object.assign(sb.style, { font: "italic 22px/1.15 'FileSerifI',Georgia,serif", color: '#BDB7AC', marginTop: '3px' });
          sb.textContent = b.sub;
        }
      }
      if (b.head) {
        head = el('div', '', cam);
        Object.assign(head.style, { position: 'absolute', left: b.x + 'px', top: (b.y - bh / 2 - 74) + 'px', transform: `translateX(-50%) rotate(${(-b.a * 0.4).toFixed(2)}deg)`,
          padding: '11px 22px 9px', background: '#121212', boxShadow: '0 8px 18px rgba(0,0,0,.4)', whiteSpace: 'nowrap', visibility: 'hidden',
          font: "29px/1 'FileType','Courier New',monospace", letterSpacing: '.14em', color: '#ECE8E0' });
        chars = [...b.head].map(ch => { const s = el('span', '', head); s.textContent = ch; s.style.opacity = '0'; return s; });
      }
      return { box, b, lab, head, chars };
    });
    const ls = (S.lines || []).map(txt => {
      const d = el('div', '', cam);
      Object.assign(d.style, { position: 'absolute', left: '150px', width: '860px', font: "68px/1.12 'FileSerif',Georgia,serif",
        color: '#ECE7DD', opacity: '0', textShadow: '0 2px 18px rgba(0,0,0,.35)' });
      d.textContent = txt;
      return d;
    });
    // the lines sit as one block, centred on the frame's height
    const lh = 82, top0 = Math.round(540 - (ls.length * lh) / 2);
    ls.forEach((d, i) => { d.style.top = (top0 + i * lh) + 'px'; });
    const mix = (a, b, p) => `rgb(${a.map((v, k) => Math.round(lerp(v, b[k], p))).join(',')})`;
    frame = t => {
      cam.style.transform = `scale(${1 + 0.03 * eInOut(seg(t, 0, S.duration))})`;
      ps.forEach(({ box, b, lab, head, chars }) => {
        const p = b.at < 0 ? 1 : seg(t, b.at - 0.3, 0.45);
        show(box, p > 0);
        const e = eOut(p);
        box.style.transform = `translateY(${lerp(-40, 0, e)}px) rotate(${lerp(b.a * 2.2, b.a, e)}deg) scale(${lerp(1.06, 1, e)})`;
        box.style.opacity = cl(p * 4, 0, 1).toFixed(3);
        const t0 = Math.max(0, b.at);
        if (lab) {
          const q = eOut(seg(t, t0 + 0.9, 0.35));
          lab.style.opacity = q.toFixed(3);
          lab.style.transform = `translateY(${lerp(10, 0, q)}px)`;
        }
        if (head) {
          const h0 = t0 + 0.3;
          show(head, t >= h0);
          const n = Math.floor((t - h0) / 0.05);
          chars.forEach((s, k) => { s.style.opacity = k < n ? '1' : '0'; });
        }
      });
      ls.forEach((d, i) => {
        const a = S.line_at[i];
        const q = eOut(seg(t, a, 0.4));
        d.style.opacity = q.toFixed(3);
        d.style.transform = `translateY(${lerp(14, 0, q)}px)`;
        const dim = i + 1 < ls.length ? eOut(seg(t, S.line_at[i + 1], 0.4)) : 0;
        d.style.color = mix([236, 231, 221], [140, 136, 130], dim);
      });
    };
  }

  if (S.type === 'table' && S.look !== 'file') {
    // real photo prints lying on a dark table: each is laid down on its moment (down from a little above, turning
    // into its angle), a soft shadow under it; a small dark caption strip sits on the first; the camera drifts in
    const st = document.createElement('style');
    st.textContent = `@font-face{font-family:'TableType';src:url(${S.font});font-display:block}`;
    document.head.appendChild(st);
    if (document.fonts && document.fonts.load) waits.push(document.fonts.load("28px TableType"));
    const cam = el('div', 'world');
    pic(S.ground, 'layer', cam, FW, FH);
    const ps = S.prints.map((b, i) => {
      const box = el('div', '', cam);
      const bw = b.w + 28, bh = b.h + 28;
      Object.assign(box.style, { position: 'absolute', left: (b.x - bw / 2) + 'px', top: (b.y - bh / 2) + 'px', width: bw + 'px', height: bh + 'px',
        background: '#F1EEE6', boxShadow: '0 22px 46px rgba(0,0,0,.62), 0 3px 8px rgba(0,0,0,.5)', visibility: 'hidden', transformOrigin: '50% 50%' });
      const im = pic(b.src, 'layer', box, b.w, b.h);
      Object.assign(im.style, { left: '14px', top: '14px', filter: 'saturate(.82) contrast(1.04)' });
      if (i === 0 && S.caption) {
        const c = el('div', '', box);
        Object.assign(c.style, { position: 'absolute', left: '-14px', bottom: '-30px', padding: '9px 20px 7px', background: '#17171A', color: '#EDE8DC',
          font: "28px/1.1 'TableType','Courier New',monospace", letterSpacing: '.02em', whiteSpace: 'nowrap', boxShadow: '0 6px 14px rgba(0,0,0,.5)' });
        c.textContent = S.caption;
      }
      return { box, b };
    });
    frame = t => {
      cam.style.transform = `scale(${1 + 0.035 * eInOut(seg(t, 0, S.duration))})`;
      ps.forEach(({ box, b }) => {
        const p = seg(t, b.at - 0.3, 0.42);
        show(box, p > 0);
        const e = eOut(p);
        box.style.transform = `translateY(${lerp(-46, 0, e)}px) rotate(${lerp(b.a * 2.4, b.a, e)}deg) scale(${lerp(1.07, 1, e)})`;
        box.style.opacity = cl(p * 4, 0, 1).toFixed(3);
      });
    };
  }

  if (S.type === 'tilt') {
    // a tall real photo filling the width of the frame: the camera starts at the top and travels down to the
    // subject, with a slow push — a portrait read from the hair to the hands
    const cam = el('div', 'cam');
    const plate = pic(S.plate, 'layer', cam, S.cw, S.ch);
    const vig = el('div', 'vig');
    vig.style.opacity = '0.5';
    frame = t => {
      const D = S.duration;
      const s0 = FW / S.cw;                                 // fit the width
      const z = 1.02 + 0.07 * eInOut(seg(t, 0, D));
      const s = s0 * z;
      const hv = FH / s;                                     // the frame's height in plate pixels
      const yEnd = cl(S.focus_y * S.ch - hv * 0.5, 0, S.ch - hv);
      const y = lerp(0, yEnd, eInOut(seg(t, 0.15, D - 0.5)));
      const x = (S.cw - FW / s) / 2;
      cam.style.transform = `scale(${s}) translate(${-x}px,${-y}px)`;
      cam.style.opacity = (1 - seg(t, D - 0.3, 0.3)).toFixed(3);
    };
  }

  if (S.type === 'card') {
    // DISCOVERY's person card (from the reference's 0:40): a dark page; a red circle swells in on the left; the person,
    // cut out of their real photo in black and white, rises into place in front of it; a thin red rule draws down
    // beside them and the name is typed in red typewriter capitals, a line of who they are typed under it
    const st = document.createElement('style');
    st.textContent = `@font-face{font-family:'CardType';src:url(${S.type_face});font-display:block}` +
      (S.sub_face ? `@font-face{font-family:'CardSub';src:url(${S.sub_face});font-display:block}` : '');
    document.head.appendChild(st);
    if (document.fonts && document.fonts.load) {
      waits.push(document.fonts.load("100px CardType"), document.fonts.load("30px CardSub"));
    }
    const acc = S.accent || '#C9262C';
    const g = el('div', 'ground');
    g.style.background = 'radial-gradient(ellipse at 58% 46%,#2A2A2D 0%,#1B1B1D 48%,#0E0E10 100%)';
    // faint diagonal paper texture so the black is not flat
    const tex = el('div', 'ground');
    tex.style.background = 'repeating-linear-gradient(115deg,rgba(255,255,255,.018) 0 2px,rgba(0,0,0,0) 2px 7px)';
    const cx = 430, cy = 640, R = 300;
    const circ = el('div', 'layer');
    Object.assign(circ.style, { left: (cx - R) + 'px', top: (cy - R) + 'px', width: 2 * R + 'px', height: 2 * R + 'px',
      borderRadius: '50%', background: `radial-gradient(circle at 42% 38%,${acc} 0%,${acc} 55%,rgba(0,0,0,.28) 100%)`,
      backgroundColor: acc, transformOrigin: '50% 50%', boxShadow: '0 30px 80px rgba(0,0,0,.45)' });
    const holder = el('div', 'layer');
    const pw = S.pw, ph = S.ph;
    Object.assign(holder.style, { left: (cx - pw / 2) + 'px', top: (1060 - ph) + 'px', width: pw + 'px', height: ph + 'px',
      transformOrigin: '50% 100%', filter: 'drop-shadow(0 18px 26px rgba(0,0,0,.55))' });
    pic(S.person, 'layer', holder, pw, ph);
    const rule = el('div', 'layer');
    Object.assign(rule.style, { left: '880px', top: '360px', width: '3px', height: '0px', background: acc, opacity: '.85' });
    const name = el('div', 'layer');
    Object.assign(name.style, { left: '930px', top: '0px', width: '940px', height: '1080px', display: 'flex',
      flexDirection: 'column', justifyContent: 'center' });
    const nm = el('div', '', name);
    Object.assign(nm.style, { fontFamily: 'CardType, monospace', color: acc, fontSize: '118px', lineHeight: '1.02',
      letterSpacing: '.02em', whiteSpace: 'nowrap', alignSelf: 'flex-start' });
    const chars = [...String(S.name || '')].map(c => { const s = el('span', '', nm); s.textContent = c;
      s.style.visibility = 'hidden'; s.style.whiteSpace = 'pre'; return s; });
    const sub = el('div', '', name);
    Object.assign(sub.style, { fontFamily: 'CardSub, CardType, monospace', color: 'rgba(240,236,228,.82)', fontSize: '36px',
      marginTop: '26px', letterSpacing: '.03em', maxWidth: '900px' });
    const subs = [...String(S.sub || '')].map(c => { const s = el('span', '', sub); s.textContent = c;
      s.style.visibility = 'hidden'; s.style.whiteSpace = 'pre-wrap'; return s; });
    let fitted = false;
    frame = t => {
      const D = S.duration;
      if (!fitted) {                                          // a long name shrinks to fit its column once, measured
        fitted = true;
        for (let fs = 118; fs > 60 && nm.offsetWidth > 930; fs -= 6) nm.style.fontSize = (fs - 6) + 'px';
      }
      const pc = seg(t, 0.1, 0.45);
      circ.style.transform = `scale(${lerp(0.2, 1, eBack(pc))})`;
      circ.style.opacity = cl(pc * 3, 0, 1).toFixed(3);
      const pp = seg(t, 0.22, 0.55);
      holder.style.opacity = cl(pp * 2.2, 0, 1).toFixed(3);
      holder.style.transform = `translateY(${lerp(70, 0, eOut(pp))}px) scale(${1 + 0.035 * eInOut(seg(t, 0.4, D))})`;
      rule.style.height = (lerp(0, 360, eOut(seg(t, 0.35, 0.45)))).toFixed(1) + 'px';
      const t0 = 0.55, step = 0.075;
      chars.forEach((s, i) => show(s, t >= t0 + i * step));
      const s0 = t0 + chars.length * step + 0.25, sstep = 0.03;
      subs.forEach((s, i) => show(s, t >= s0 + i * sstep));
      const out = 1 - seg(t, D - 0.3, 0.3);
      root.style.opacity = out.toFixed(3);
    };
  }

  const fonts = document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve();
  Promise.all(waits.concat([fonts]))
    .then(() => Promise.all(Array.from(document.images).map(i => (i.decode ? i.decode().catch(() => null) : null))))
    .then(() => {
      window.renderFrame = t => frame(t);
      frame(0);
      window.__ready = true;
    });
})();
