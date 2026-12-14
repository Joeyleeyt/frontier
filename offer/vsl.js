// The sales video's pictures (offer_vsl.py) — one scene a page, rendered frame by frame (window.renderFrame(t), t in s).
// S = {scene, dur, palette, labels, title, subtitle, cover, ...} is set by offer_vsl.scene_spec before the page loads.
//   cover      the book itself, turning towards the viewer, its title and what it is beside it
//   holding    the host holding his book (the photograph offer.py drew), slowly closer
//   card       one numbered piece's drawing card, its number and title beside it
//   pages      real pages of the book, laid out one after another
//   count      the drawing cards landing on the table while a counter runs up to the whole book
//   toc        the parts of the book, one line after another
//   fit        who it is for / who it is not for
//   guarantee  the money-back guarantee as a stamp
//   offer      the product card: cover, what you get, the price, the button under the video
//   photo      the host's portrait when no presenter service could draw him talking
//   lower      (transparent) the host's name label over his first appearance, with the AI-generated tag
// The book's own colours and fonts (offer_render.theme / font_css): the video, the page and the PDF look like one thing.
// Everything on screen is computed from t alone, so any frame can be rendered in any order. Text goes in as text.
(function () {
  const S = window.S || {};
  const P = S.palette || {};
  const L = S.labels || {};
  const PAPER = P.paper || '#F3EADB', INK = P.ink || '#241C15', ACC = P.accent || '#A3381F', ACC2 = P.accent2 || '#2F5D3A';
  const W = 1920, H = 1080;
  const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
  const smooth = (x) => { x = clamp(x); return x * x * (3 - 2 * x); };
  const outCubic = (x) => { x = clamp(x); return 1 - Math.pow(1 - x, 3); };
  const outBack = (x) => { x = clamp(x); const c = 1.3; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };
  const seeded = (i) => { const s = Math.sin(i * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); };
  const el = (tag, cls, parent, text) => { const e = document.createElement(tag); if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = String(text); (parent || document.body).appendChild(e); return e; };
  const img = (parent, src, cls) => { const i = el('img', cls || '', parent); if (src) i.src = src; return i; };
  // an element that comes in: fade + a short rise, from `at` seconds, over `len`
  const enter = (e, t, at, len = 0.5, rise = 26) => { const a = outCubic((t - at) / len);
    e.style.opacity = String(a); e.style.transform = `translateY(${(1 - a) * rise}px)`; };

  const css = `
  html,body{margin:0;width:${W}px;height:${H}px;overflow:hidden;background:${S.scene === 'lower' ? 'transparent' : PAPER}}
  *{box-sizing:border-box}
  .paperbg{position:absolute;inset:0;background:
    radial-gradient(ellipse at 50% 42%,rgba(255,250,236,.6),rgba(255,250,236,0) 62%),
    radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 52%,rgba(92,52,18,.38) 100%),${PAPER}}
  .paperbg:before{content:"";position:absolute;inset:0;mix-blend-mode:multiply;opacity:.9;background:
    url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='400' height='400'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='3' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 .35  0 0 0 0 .25  0 0 0 0 .15  0 0 0 .1 0'/></filter><rect width='400' height='400' filter='url(%23n)'/></svg>")}
  .table{position:absolute;inset:0;background:
    radial-gradient(ellipse at 50% 45%,rgba(255,235,200,.10),rgba(0,0,0,0) 60%),
    radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 55%,rgba(0,0,0,.5) 100%),#5a4a3c}
  .stage{position:absolute;inset:0;transform-origin:50% 50%}
  .k{font-family:Cond;font-weight:700;letter-spacing:6px;text-transform:uppercase;color:${ACC}}
  .book{position:absolute;transform-origin:30% 50%}
  .book img{display:block;width:100%;border-radius:2px 5px 5px 2px}
  .book:before{content:"";position:absolute;left:0;top:0;bottom:0;width:7%;z-index:2;border-radius:2px 0 0 2px;
    background:linear-gradient(90deg,rgba(0,0,0,.34),rgba(255,255,255,.16) 45%,rgba(0,0,0,.08) 70%,rgba(0,0,0,0))}
  .book:after{content:"";position:absolute;right:-12px;top:8px;bottom:8px;width:14px;z-index:-1;border-radius:0 4px 4px 0;
    background:repeating-linear-gradient(180deg,#f7f1e4 0 2px,#e2d8c4 2px 3px)}
  .col{position:absolute}
  .title{font-family:Display;color:${INK};line-height:.98;text-transform:uppercase}
  .sub{font-family:Book;font-style:italic;color:${INK};opacity:.72;line-height:1.3}
  .facts{font-family:Cond;font-weight:600;letter-spacing:2px;color:${INK};opacity:.78;text-transform:uppercase}
  .print{position:absolute;background:#FBF8F1;padding:18px;box-shadow:0 30px 60px rgba(0,0,0,.36),0 3px 8px rgba(0,0,0,.24)}
  .print img{display:block;width:100%}
  .head{font-family:Slab;font-weight:800;color:${INK};line-height:1.06}
  .part{font-family:Book;font-style:italic;color:${INK};opacity:.66}
  .page{position:absolute;width:640px;box-shadow:0 26px 54px rgba(0,0,0,.38),0 2px 6px rgba(0,0,0,.2);background:#fff}
  .page img{display:block;width:100%}
  .sheet{position:absolute;width:600px;border:1px solid rgba(0,0,0,.15);box-shadow:0 18px 36px rgba(0,0,0,.45)}
  .sheet img{display:block;width:100%}
  .count{position:absolute;left:50%;top:812px;transform:translateX(-50%);background:${PAPER};padding:16px 44px 10px;
    font-family:Display;font-size:104px;line-height:1;color:${INK};text-transform:uppercase;white-space:nowrap;
    box-shadow:0 18px 40px rgba(0,0,0,.5)}
  .count b{color:${ACC};font-weight:400}
  .count small{font-size:68px}
  .row{display:flex;align-items:baseline;gap:28px;margin:0 0 26px}
  .row i{font-family:Cond;font-style:normal;font-weight:700;font-size:34px;letter-spacing:4px;color:${ACC};width:120px;flex:none}
  .row b{font-family:Slab;font-weight:700;font-size:54px;color:${INK};line-height:1.1}
  .rule{height:4px;background:${ACC};width:160px;margin:26px 0 54px}
  .list h3{font-family:Slab;font-weight:800;font-size:56px;color:${INK};margin:0 0 34px}
  .li{display:flex;gap:24px;align-items:flex-start;font-family:Book;font-size:44px;line-height:1.25;color:${INK};margin:0 0 28px}
  .li span.m{flex:none;width:58px;height:58px;border-radius:50%;display:flex;align-items:center;justify-content:center;
    font-family:Slab;font-weight:800;font-size:36px;color:#fff;margin-top:-2px}
  .seal{position:absolute;width:520px;height:520px;border-radius:50%;display:flex;flex-direction:column;align-items:center;
    justify-content:center;color:${ACC};border:12px solid ${ACC};box-shadow:inset 0 0 0 10px ${PAPER},inset 0 0 0 14px ${ACC}}
  .seal b{font-family:Display;font-weight:400;font-size:236px;line-height:.9}
  .seal span{font-family:Cond;font-weight:700;font-size:56px;letter-spacing:10px;text-transform:uppercase;margin-top:6px}
  .gh{font-family:Display;color:${INK};text-transform:uppercase;line-height:1.02}
  .ocard{position:absolute;left:170px;top:120px;width:1580px;height:800px;border-radius:18px;padding:70px 80px;display:flex;gap:80px;
    background:radial-gradient(ellipse at 40% 30%,#fffaf0,${PAPER});border:1.5px solid rgba(0,0,0,.12);
    box-shadow:0 30px 70px rgba(0,0,0,.30),0 2px 6px rgba(0,0,0,.18)}
  .ocard .book{position:relative;width:430px;flex:none;align-self:center}
  .ot{font-family:Slab;font-weight:800;color:${INK};line-height:1.04;text-transform:uppercase}
  .ow{font-family:Book;font-size:40px;color:${INK};opacity:.72;margin:18px 0 0}
  .op{font-family:Display;font-size:150px;line-height:1;color:${ACC};margin:34px 0 6px}
  .oo{font-family:Cond;font-weight:600;font-size:38px;letter-spacing:2px;color:${INK};opacity:.8;text-transform:uppercase}
  .btn{display:inline-block;margin-top:40px;background:${ACC};color:#fff;font-family:Slab;font-weight:800;font-size:50px;
    padding:22px 56px 24px;border-radius:999px;box-shadow:0 12px 26px rgba(0,0,0,.25)}
  .below{display:flex;align-items:center;gap:18px;margin-top:22px;font-family:Cond;font-weight:700;font-size:36px;
    letter-spacing:2px;color:${INK};text-transform:uppercase}
  .below svg{width:46px;height:46px}
  .fine{position:absolute;left:170px;bottom:56px;font-family:Book;font-style:italic;font-size:28px;color:${INK};opacity:.6}
  .full{position:absolute;inset:0;overflow:hidden}
  .full img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;transform-origin:50% 38%}
  .vig{position:absolute;inset:0;background:radial-gradient(ellipse at 50% 45%,rgba(0,0,0,0) 58%,rgba(0,0,0,.32) 100%)}
  .lt{position:absolute;left:96px;top:590px;display:flex;flex-direction:column;align-items:flex-start;gap:12px}
  .lt .nm{background:${PAPER};color:${INK};font-family:Slab;font-weight:800;font-size:54px;line-height:1;padding:20px 34px 18px;
    box-shadow:0 14px 30px rgba(0,0,0,.35);border-left:10px solid ${ACC}}
  .lt .ro{background:rgba(20,14,10,.78);color:#f6efe2;font-family:Book;font-size:32px;padding:10px 26px 12px;margin-left:10px}
  .lt .ai{background:${ACC};color:#fff;font-family:Cond;font-weight:700;font-size:25px;letter-spacing:3px;text-transform:uppercase;
    padding:7px 16px 6px;margin-left:10px;border-radius:4px}
  `;
  el('style', '', document.head, css);

  // shrink a text box until it fits: max width/height in px, never below min px
  function fit(e, maxW, maxH, min) {
    let s = parseFloat(getComputedStyle(e).fontSize), g = 0;
    while (g++ < 120 && s > min && (e.scrollWidth > maxW + 1 || e.offsetHeight > maxH + 1)) { s -= 2; e.style.fontSize = s + 'px'; }
  }
  const FIT = [];
  const R = {};
  const scene = S.scene;

  function bookEl(parent, w) {
    const b = el('div', 'book', parent);
    b.style.width = w + 'px';
    img(b, S.cover);
    return b;
  }

  // ── cover ──
  function buildCover() {
    el('div', 'paperbg');
    R.st = el('div', 'stage');
    R.book = bookEl(R.st, 500);
    R.book.style.left = '250px'; R.book.style.top = '160px';
    const c = el('div', 'col', R.st); c.style.cssText = 'left:900px;top:0;width:860px;height:1080px;display:flex;flex-direction:column;justify-content:center';
    R.k = el('div', 'k', c, S.kicker || ''); R.k.style.fontSize = '34px'; R.k.style.marginBottom = '26px';
    R.t = el('div', 'title', c, S.title || ''); R.t.style.fontSize = '112px';
    R.s = el('div', 'sub', c, S.subtitle || ''); R.s.style.cssText += ';font-size:42px;margin-top:30px';
    R.f = el('div', 'facts', c, S.what || ''); R.f.style.cssText += ';font-size:38px;margin-top:40px';
    FIT.push([R.t, 860, 380, 54], [R.s, 860, 170, 28]);
  }
  function frameCover(t) {
    const D = S.dur, a = outCubic(t / 0.7);
    R.st.style.transform = `scale(${1 + 0.035 * smooth(t / D)})`;
    R.book.style.opacity = String(clamp(t / 0.25));
    R.book.style.transform = `translateX(${-70 * (1 - a)}px) perspective(1800px) rotateY(${-16 + 9 * smooth(t / Math.max(2.5, D))}deg)`;
    R.book.style.filter = `drop-shadow(${24 + 10 * a}px ${30 + 10 * a}px 34px rgba(40,20,5,.42))`;
    enter(R.k, t, 0.35); enter(R.t, t, 0.55); enter(R.s, t, 0.85); enter(R.f, t, 1.1);
  }

  // ── a photograph, full frame, slowly closer (holding / photo) ──
  function buildFull() {
    const f = el('div', 'full');
    R.im = img(f, S.photo);
    el('div', 'vig', f);
    if (scene === 'photo' && S.lower) buildLower();
  }
  function frameFull(t) {
    R.im.style.transform = `scale(${1.0 + 0.06 * smooth(t / Math.max(3, S.dur))})`;
    if (R.lt) frameLower(t);
  }

  // ── one card ──
  function buildCard() {
    el('div', 'paperbg');
    R.st = el('div', 'stage');
    R.pr = el('div', 'print', R.st); R.pr.style.cssText += ';left:110px;top:170px;width:1140px';
    img(R.pr, S.img);
    const c = el('div', 'col', R.st); c.style.cssText = 'left:1330px;top:0;width:480px;height:1080px;display:flex;flex-direction:column;justify-content:center';
    R.k = el('div', 'k', c, S.kicker || ''); R.k.style.fontSize = '44px'; R.k.style.marginBottom = '22px';
    R.t = el('div', 'head', c, S.head || ''); R.t.style.fontSize = '62px';
    R.s = el('div', 'part', c, S.part || ''); R.s.style.cssText += ';font-size:34px;margin-top:26px';
    FIT.push([R.t, 480, 420, 34], [R.s, 480, 140, 24]);
  }
  function frameCard(t) {
    const D = S.dur, a = outCubic(t / 0.6);
    R.st.style.transform = `scale(${1 + 0.03 * smooth(t / D)})`;
    R.pr.style.opacity = String(clamp(t / 0.2));
    R.pr.style.transform = `translateY(${60 * (1 - a)}px) rotate(${-1.6 + 2.6 * (1 - a)}deg)`;
    enter(R.k, t, 0.4); enter(R.t, t, 0.6); enter(R.s, t, 0.85);
  }

  // ── pages ──
  function buildPages() {
    el('div', 'paperbg');
    R.st = el('div', 'stage');
    const n = (S.pages || []).length || 1;
    R.pages = (S.pages || []).map((src, i) => { const p = el('div', 'page', R.st); img(p, src); return p; });
    R.n = n;
  }
  function framePages(t) {
    const D = S.dur, n = R.n;
    R.st.style.transform = `scale(${1 + 0.04 * smooth(t / D)})`;
    const xs = n === 1 ? [640] : n === 2 ? [420, 860] : [230, 640, 1050];
    const rots = n === 1 ? [-1.2] : n === 2 ? [-4, 3] : [-5, -0.6, 4.2];
    const step = Math.min(0.55, Math.max(0.3, (D - 1.2) / Math.max(1, n)));
    R.pages.forEach((p, i) => {
      const a = outCubic((t - 0.1 - i * step) / 0.6);
      p.style.opacity = String(clamp((t - 0.1 - i * step) / 0.15));
      p.style.transform = `translate(${xs[i]}px,${70 + 120 * (1 - a) + (i % 2) * 20}px) rotate(${rots[i] + 4 * (1 - a)}deg)`;
      p.style.zIndex = String(i);
    });
  }

  // ── the pile and the counter ──
  function buildCount() {
    el('div', 'table');
    R.st = el('div', 'stage');
    R.sheets = (S.sheets || []).map((src) => { const sh = el('div', 'sheet', R.st); img(sh, src); return sh; });
    R.count = el('div', 'count');
    R.cb = el('b', '', R.count); el('span', '', R.count, ' '); R.cs = el('small', '', R.count, S.unit || '');
  }
  function frameCount(t) {
    const D = S.dur, n = R.sheets.length || 1;
    const land = Math.min(0.62 * D, 5.2), step = land / n, cols = 4, rows = Math.ceil(n / cols);
    R.st.style.transform = `scale(${1 + 0.06 * smooth(t / D)})`;
    R.sheets.forEach((sh, i) => {
      const c = i % cols, r = Math.floor(i / cols);
      const bx = 150 + c * 430 + (seeded(i) - 0.5) * 90 + (r % 2) * 60;
      const by = 60 + r * (680 / Math.max(1, rows - 0.4)) + (seeded(i + 9) - 0.5) * 60;
      const rot = (seeded(i + 3) - 0.5) * 14;
      const k = (t - i * step) / 0.42, a = outCubic(k);
      sh.style.opacity = String(clamp(k * 3));
      sh.style.transform = `translate(${bx}px,${by - 70 * (1 - a)}px) rotate(${rot + 6 * (1 - a)}deg) scale(${1.22 - 0.22 * a})`;
      sh.style.zIndex = String(i);
    });
    const total = S.total || n;
    const v = Math.max(1, Math.round(total * (0.3 + 0.7 * outCubic(clamp(t / (land + 0.4))))));
    R.cb.textContent = String(v);
    const ca = outBack((t - 0.25) / 0.5);
    R.count.style.transform = `translateX(-50%) translateY(${(1 - ca) * 260}px)`;
  }

  // ── the contents ──
  function buildToc() {
    el('div', 'paperbg');
    R.st = el('div', 'stage');
    const c = el('div', 'col', R.st); c.style.cssText = 'left:220px;top:130px;width:1480px';
    R.h = el('div', 'title', c, S.head || ''); R.h.style.fontSize = '92px';
    R.rule = el('div', 'rule', c);
    R.rows = (S.parts || []).map((x, i) => { const r = el('div', 'row', c); el('i', '', r, String(i + 1).padStart(2, '0')); el('b', '', r, x); return r; });
    const n = R.rows.length;
    if (n > 6) R.rows.forEach((r) => { r.querySelector('b').style.fontSize = '44px'; r.style.marginBottom = '16px'; });
  }
  function frameToc(t) {
    const D = S.dur;
    R.st.style.transform = `scale(${1 + 0.03 * smooth(t / D)})`;
    enter(R.h, t, 0.1);
    R.rule.style.width = (160 * outCubic((t - 0.3) / 0.5)) + 'px';
    const step = Math.min(0.45, Math.max(0.2, (D - 1.5) / Math.max(1, R.rows.length)));
    R.rows.forEach((r, i) => enter(r, t, 0.5 + i * step, 0.45, 18));
  }

  // ── for you / not for you ──
  function buildFit() {
    el('div', 'paperbg');
    R.st = el('div', 'stage');
    const mk = (left, head, items, yes) => {
      const c = el('div', 'col list', R.st); c.style.cssText = `left:${left}px;top:170px;width:760px`;
      const h = el('h3', '', c, head);
      const rows = items.map((x) => { const r = el('div', 'li', c); const m = el('span', 'm', r, yes ? '✓' : '✕');
        m.style.background = yes ? ACC2 : ACC; el('span', '', r, x); return r; });
      return [h].concat(rows);
    };
    R.a = mk(150, L.for || '', S.yes || [], true);
    R.b = mk(1010, L.not || '', S.no || [], false);
  }
  function frameFit(t) {
    const D = S.dur;
    R.st.style.transform = `scale(${1 + 0.025 * smooth(t / D)})`;
    const all = R.a.concat(R.b), step = Math.min(0.5, Math.max(0.22, (D - 1.6) / all.length));
    all.forEach((e, i) => enter(e, t, 0.15 + i * step, 0.45, 18));
  }

  // ── the guarantee ──
  function buildGuarantee() {
    el('div', 'paperbg');
    R.st = el('div', 'stage');
    R.seal = el('div', 'seal', R.st); R.seal.style.left = '230px'; R.seal.style.top = '280px';
    el('b', '', R.seal, String(S.days || 14)); el('span', '', R.seal, L.days || '');
    const c = el('div', 'col', R.st); c.style.cssText = 'left:900px;top:0;width:860px;height:1080px;display:flex;flex-direction:column;justify-content:center';
    R.g = el('div', 'gh', c, `${S.days || 14} ${L.days || ''} — ${L.guarantee || ''}`); R.g.style.fontSize = '96px';
    FIT.push([R.g, 860, 560, 48]);
  }
  function frameGuarantee(t) {
    const D = S.dur, a = outBack(t / 0.55);
    R.st.style.transform = `scale(${1 + 0.03 * smooth(t / D)})`;
    R.seal.style.opacity = String(clamp(t / 0.12));
    R.seal.style.transform = `scale(${1.5 - 0.5 * a}) rotate(${-8 + 2 * (1 - a)}deg)`;
    enter(R.g, t, 0.5);
  }

  // ── the offer card ──
  function buildOffer() {
    el('div', 'paperbg');
    R.st = el('div', 'stage');
    R.card = el('div', 'ocard', R.st);
    R.book = bookEl(R.card, 430);
    const c = el('div', '', R.card); c.style.cssText = 'flex:1;display:flex;flex-direction:column;justify-content:center;min-width:0';
    R.t = el('div', 'ot', c, S.title || ''); R.t.style.fontSize = '66px';
    R.w = el('div', 'ow', c, S.what || '');
    R.p = el('div', 'op', c, S.price || '');
    R.o = el('div', 'oo', c, L.once || '');
    const bw = el('div', '', c); R.b = el('div', 'btn', bw, L.button || '');
    R.bl = el('div', 'below', c);
    R.bl.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="${ACC}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v15M5 12l7 7 7-7"/></svg>`;
    el('span', '', R.bl, L.below || '');
    R.fine = el('div', 'fine', null, S.fine || '');
    FIT.push([R.t, 940, 230, 36]);
  }
  function frameOffer(t) {
    const D = S.dur, a = outCubic(t / 0.6);
    R.st.style.transform = `scale(${1 + 0.02 * smooth(t / D)})`;
    R.card.style.opacity = String(clamp(t / 0.25));
    R.card.style.transform = `translateY(${36 * (1 - a)}px) scale(${0.97 + 0.03 * a})`;
    R.book.style.transform = `perspective(1800px) rotateY(${-12 + 6 * smooth(t / Math.max(2.5, D))}deg)`;
    R.book.style.filter = 'drop-shadow(18px 24px 26px rgba(40,20,5,.4))';
    enter(R.t, t, 0.35); enter(R.w, t, 0.55); enter(R.p, t, 0.8, 0.5, 40); enter(R.o, t, 1.0);
    enter(R.b, t, 1.25, 0.5, 30); enter(R.bl, t, 1.5);
    const svg = R.bl.querySelector('svg');
    if (svg) svg.style.transform = `translateY(${Math.sin(Math.max(0, t - 1.5) * 4.2) * 7}px)`;
    enter(R.fine, t, 1.6, 0.6, 0);
  }

  // ── the name label (over the first host shot; on the portrait when he cannot be drawn talking) ──
  function buildLower() {
    R.lt = el('div', 'lt');
    R.ltn = el('div', 'nm', R.lt, S.name || '');
    R.ltr = L.role ? el('div', 'ro', R.lt, L.role) : null;
    R.lta = L.ai ? el('div', 'ai', R.lt, L.ai) : null;
  }
  function frameLower(t) {
    const life = Math.min(S.dur, 5.2), out = smooth((t - (life - 0.55)) / 0.5);
    [R.ltn, R.ltr, R.lta].forEach((e, i) => {
      if (!e) return;
      const a = outCubic((t - 0.25 - i * 0.18) / 0.5);
      e.style.opacity = String(a * (1 - out));
      e.style.transform = `translateX(${-60 * (1 - a) - 40 * out}px)`;
    });
  }

  const B = { cover: buildCover, holding: buildFull, photo: buildFull, card: buildCard, pages: buildPages,
    count: buildCount, toc: buildToc, fit: buildFit, guarantee: buildGuarantee, offer: buildOffer, lower: buildLower };
  const F = { cover: frameCover, holding: frameFull, photo: frameFull, card: frameCard, pages: framePages,
    count: frameCount, toc: frameToc, fit: frameFit, guarantee: frameGuarantee, offer: frameOffer, lower: frameLower };
  (B[scene] || buildCover)();
  window.renderFrame = function (t) { (F[scene] || frameCover)(t); };
  const imgs = Array.from(document.images);
  Promise.all([document.fonts.ready, ...imgs.map((im) => im.complete ? 1 : new Promise((r) => { im.onload = im.onerror = r; }))])
    .then(() => { FIT.forEach((x) => fit(x[0], x[1], x[2], x[3])); window.renderFrame(0); window.__ready = true; });
})();
