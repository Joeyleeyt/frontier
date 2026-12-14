// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/learn.js (P6) — Learn & help (#/learn)
// The classic page's help, word for word, laid out properly: "Stuck on anything? Ask Claude Code first…",
// "Make it yours — a two-minute tutorial", "Sell your own book from your channel", the keyboard shortcuts, the guides in
// the Frontier folder (names in mono), the "Get updates" Whop banner and the credits.
// Deep links: #/learn?s=yours | book | keys | guides | updates (scrolls to that section)
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, esc, bus, icon, kbd, platform, copyText, reducedMotion, VERSION } from '../core.js';
import { openAskClaude, openShortcuts } from '../shell.js';

const UPDATES_URL = 'https://whop.com/frontierhq/frontier-access/';
const ROBIN_URL = 'https://x.com/primalrobin';

// ui.html "make it yours" — verbatim
const YOURS = {
  lead: '<b>Nothing here is locked.</b> Every channel is one file in <code>styles/</code>; every graphic, caption style, footage source and voice is a setting or a small script you own. Open this folder in Claude Code and say what you want.',
  items: [
    ['type', '<b>Your own script.</b> Paste it into Options → <i>Your own script</i>. The video is as long as your script; the length field is ignored.'],
    ['users', '<b>Learn from the channels you admire.</b> Paste two or three of their scripts or transcripts into Claude Code and say <i>“write our script prompt in this voice”</i>. Claude turns them into <code>prompts.outline</code> and <code>prompts.script</code> of your style, and every video after that reads like them.'],
    ['sparkles', '<b>A new channel in a sentence.</b> <i>“Make a true-crime style from DOSSIER, darker, red accent, captions bigger.”</i> Claude copies the style file, changes what you named, renders a preview and looks at it before it says done.'],
    ['sliders', '<b>Anything else.</b> Fonts, colours, where the captions sit, which graphics the director may use, how much stock versus YouTube footage, the music, the narrator — all in the style file or in Options.'],
    ['eye', '<b>See it first.</b> <code>samples/</code> holds one finished video per channel; <code>python kits.py preview &lt;kit&gt;</code> renders every graphic of a look without spending anything.'],
  ],
  foot: 'README → <i>Make it yours</i> has the commands; <code class="ln-file">README-STYLES.md</code> explains every channel.',
};
// ui.html "sell a product" — verbatim
const BOOK = {
  lead: '<b>Your presenter already teaches something — sell the finished version of it.</b> Open this folder in Claude Code and say <i>“build a product for my channel”</i>. It makes, in about an hour:',
  items: [
    ['book', '<b>The book</b> — 60 numbered, illustrated lessons in a PDF (what you need, the steps with real numbers, why it works, how people ruin it, where it doesn\'t hold), a problem index and a one-page cheat sheet. Fact-checked.'],
    ['globe', '<b>The page that sells it</b> — a long landing page, terms and refund pages, a Stripe checkout and a download page, ready to publish on Vercel. A launch guide PDF walks you through Stripe, Vercel and your domain.'],
    ['video', '<b>The videos sell it for you</b> — the <b>PITMASTER</b> style (or any style you attach the book to) mentions a real lesson halfway through, shows the book and a card with a QR code, and puts the video\'s own short link first in the description, so Stripe shows which video sold each copy.'],
  ],
  foot: '<code class="ln-file">README-OFFER.md</code> has the commands; <code class="ln-file">offer/PLAYBOOK.md</code> is how it should look.',
};
// the guides that ship in the Frontier folder (first line of each file, shortened)
const GUIDES = [
  { group: 'Start here', files: [
    ['README.md', 'Your keys and the three setups that work, every option, what a video costs, install and run.'],
    ['README-STUDIO.md', 'This app: what each page does, the classic page and FRONTIER_CLASSIC=1.'],
    ['README-SHORTS.md', 'Short-form: 9:16 videos with an AI presenter for any niche, with or without a product — the steps, budget tiers, keys and costs.'],
    ['README-STYLES.md', 'The look kits — every channel style and what makes it different.'],
    ['README-RENDER-FARM.md', 'Cloud render: rented machines that make the videos while your computer is off.'],
    ['README-OFFER.md', 'A product for your channel: the lesson book, the page that sells it, the launch.'],
    ['offer/PLAYBOOK.md', 'The bar a channel product is held to — how it should look.'],
  ] },
  { group: 'Built into Frontier', files: [
    ['README-MAPS.md', 'Map animations that appear whenever the voice names a place that matters.'],
    ['README-HEADLINES.md', 'The real article behind a claim, on screen, the sentence highlighted.'],
    ['README-PHOTO-FX.md', 'Photo spotlight, real objects and depth pop — three ways a picture comes alive.'],
    ['README-VOX-STYLE.md', 'Vox-style scenes: moments told as hand-cut paper collage.'],
    ['README-2D-STORIES.md', 'A story channel in flat 2D pictures, the same main character in every one.'],
  ] },
  { group: 'Styles', files: [
    ['README-HORIZON.md', 'HORIZON — the data documentary: big questions answered with real numbers.'],
    ['README-FOLIO.md', 'FOLIO — the illustrated explainer, drawn entirely in code.'],
    ['README-ALMANAC.md', 'ALMANAC — the history of people and things, like a collector’s card.'],
    ['README-HISTORY.md', 'HISTORY — the story of a place, told in moving oil paintings.'],
    ['README-HACKER.md', 'HACKER — the cyber-war documentary, motion graphics on pure black.'],
    ['README-COURTSIDE.md', 'COURTSIDE — sports documentaries cut like a streaming film.'],
    ['README-NOCTURNE.md', 'NOCTURNE — 3D + archive: war, spies and assassinations at night.'],
    ['README-QUEST.md', 'QUEST — history played as a 3D video game.'],
  ] },
];
const SECTIONS = { yours: 'ln-yours', book: 'ln-book', keys: 'ln-keys', guides: 'ln-guides', updates: 'ln-updates', help: 'ln-stuck' };

function shortcutsHtml() {
  const then = (a, b) => `${kbd(a)}<span class="ln-then">then</span>${kbd(b)}`;
  const rows = [
    [kbd('mod+K'), 'Search styles, projects, pages and actions'],
    [kbd('/'), 'Type a new title — jumps to the composer'],
    [kbd('mod+enter'), 'Make the video (on Home)'],
    [`${kbd('mod+B')}<span class="ln-then">or</span>${kbd('[')}`, 'Show or hide the sidebar'],
    [kbd('?'), 'All shortcuts, anywhere'],
    [kbd('Esc'), 'Close a window, a menu or the drawer'],
  ];
  const go = [['H', 'Home'], ['S', 'Styles'], ['A', 'AI Avatars'], ['V', 'Voices'], ['B', 'Brand Profiles'], ['M', 'Models & Keys'],
    ['P', 'All Projects'], ['I', 'In Progress'], ['C', 'Cloud Render'], ['L', 'Learn & help']];
  return `<div class="ln-keys-grid">
    <div class="card ln-keys-card">
      <h3 class="ln-card-h">${icon('command', 16)}<span>Everywhere</span></h3>
      <dl class="ln-kbd-list">${rows.map(([k, what]) => `<div class="ln-kbd-row"><dt>${esc(what)}</dt><dd>${k}</dd></div>`).join('')}</dl>
    </div>
    <div class="card ln-keys-card">
      <h3 class="ln-card-h">${icon('arrow-right', 16)}<span>Go to a page</span></h3>
      <dl class="ln-kbd-list two">${go.map(([key, what]) => `<div class="ln-kbd-row"><dt>${esc(what)}</dt><dd>${then('G', key)}</dd></div>`).join('')}</dl>
    </div>
  </div>`;
}

function tutHtml(id, t, { ic, kicker, title, extra = '' }) {
  return `<article class="card ln-tut" id="${id}" aria-labelledby="${id}-h" tabindex="-1">
    <header class="ln-tut-head">
      <span class="icon-tile accent ln-tut-ic">${icon(ic, 20)}</span>
      <div><span class="ln-kicker">${esc(kicker)}</span><h2 id="${id}-h">${esc(title)}</h2></div>
    </header>
    <p class="ln-lead">${t.lead}</p>
    <ul class="ln-items">${t.items.map(([i, html]) => `<li><span class="ln-item-ic" aria-hidden="true">${icon(i, 16)}</span><p>${html}</p></li>`).join('')}</ul>
    <footer class="ln-tut-foot"><p>${t.foot}</p>${extra}</footer>
  </article>`;
}

function guidesHtml() {
  return GUIDES.map(g => `<div class="ln-guide-group">
    <h3 class="ln-sub-h">${esc(g.group)}</h3>
    <ul class="ln-guides">${g.files.map(([name, what]) => `<li class="ln-guide">
      <span class="ln-guide-ic" aria-hidden="true">${icon('book', 16)}</span>
      <div class="ln-guide-text"><code class="ln-file">${esc(name)}</code><p>${esc(what)}</p></div>
      <button type="button" class="btn icon ghost sm ln-copy" data-copy="${esc(name)}" aria-label="Copy the name ${esc(name)}" data-tip="Copy the name">${icon('copy', 16)}</button>
    </li>`).join('')}</ul>
  </div>`).join('');
}

export default {
  id: 'learn',
  title: 'Learn & help',
  icon: 'book',
  render(root, route) {
    const draw = () => {
      root.innerHTML = `<div class="page ln-page">
        <header class="page-head">
          <div class="ph-icon">${icon('book', 20)}</div>
          <div class="ph-text"><h1>Learn &amp; help</h1><p>Make Frontier yours, sell from your channel, and get unstuck fast.</p></div>
          <nav class="ph-actions ln-jump" aria-label="On this page">
            <a class="chip" href="#/learn?s=yours" data-s="yours">Make it yours</a>
            <a class="chip" href="#/learn?s=book" data-s="book">Sell a book</a>
            <a class="chip" href="#/learn?s=keys" data-s="keys">Shortcuts</a>
            <a class="chip" href="#/learn?s=guides" data-s="guides">Guides</a>
          </nav>
        </header>

        <section class="card ln-stuck" id="ln-stuck" aria-labelledby="ln-stuck-h" tabindex="-1">
          <span class="ln-stuck-ic" aria-hidden="true">${icon('terminal', 22)}</span>
          <div class="ln-stuck-text">
            <h2 id="ln-stuck-h" class="sr-only">Get help</h2>
            <p class="ln-stuck-lead"><b>Stuck on anything?</b> Ask Claude Code first — just describe what happened. It knows the whole tool, reads the log, and fixes technical problems for you.</p>
            <ol class="ln-steps">
              <li><span class="mono">1</span>Open this Frontier folder in Claude Code.</li>
              <li><span class="mono">2</span>Say what you did and what you saw — the video title helps.</li>
              <li><span class="mono">3</span>It reads Frontier’s log, finds the cause and fixes it.</li>
            </ol>
          </div>
          <div class="ln-stuck-act">
            <button type="button" class="btn" data-act="ask">${icon('terminal', 16)}<span>Ask Claude Code</span></button>
          </div>
        </section>

        <div class="ln-tuts">
          ${tutHtml('ln-yours', YOURS, { ic: 'wand', kicker: 'Tutorial', title: 'Make it yours — a two-minute tutorial',
            extra: `<a class="btn ghost sm" href="#/styles">${icon('styles', 16)}<span>Browse the styles</span></a>` })}
          ${tutHtml('ln-book', BOOK, { ic: 'box', kicker: 'Guide', title: 'Sell your own book from your channel',
            extra: `<a class="btn ghost sm" href="#/products">${icon('box', 16)}<span>Open Products</span></a>` })}
        </div>

        <section class="ln-sec" id="ln-keys" aria-labelledby="ln-keys-h" tabindex="-1">
          <div class="section-head"><h2 id="ln-keys-h">Keyboard shortcuts</h2><span class="spacer"></span>
            <button type="button" class="btn ghost sm" data-act="shortcuts">${icon('keyboard', 16)}<span>Press <kbd class="kbd">?</kbd> anywhere</span></button></div>
          ${shortcutsHtml()}
        </section>

        <section class="ln-sec" id="ln-guides" aria-labelledby="ln-guides-h" tabindex="-1">
          <div class="section-head"><h2 id="ln-guides-h">Guides in your Frontier folder</h2></div>
          <p class="ln-sec-sub">Every file below sits in the Frontier folder on this computer. Open it in any text editor — or open the folder in Claude Code and ask about it.</p>
          ${guidesHtml()}
        </section>

        <section class="ln-updates" id="ln-updates" aria-labelledby="ln-updates-h" tabindex="-1">
          <span class="ln-up-ic" aria-hidden="true">${icon('gift', 22)}</span>
          <div class="ln-up-text">
            <h2 id="ln-updates-h">New templates, new animations, new features</h2>
            <p>Frontier keeps getting built. Grab the latest version — and everything that ships after it — from the Whop.</p>
          </div>
          <a class="btn primary ln-up-btn" href="${UPDATES_URL}" target="_blank" rel="noopener"><span>Get updates</span>${icon('arrow-right', 16)}</a>
        </section>

        <footer class="ln-credits">
          <div class="ln-cred-row">
            <span class="ln-by">FRONTIER · made by <a href="${ROBIN_URL}" target="_blank" rel="noopener">Primal Robin</a></span>
          </div>
          <div class="ln-cred-row subtle-row">
            <span>Frontier <span class="mono">${esc(VERSION)}</span> on this ${platform.isMac ? 'Mac' : platform.isWindows ? 'PC' : 'computer'}</span>
            <a class="link-quiet" href="/classic">Open the classic page</a>
          </div>
        </footer>
      </div>`;
    };
    draw();

    const jump = (s, smooth = true) => {
      const id = SECTIONS[s];
      const el = id && document.getElementById(id);
      if (!el) return;
      el.scrollIntoView({ behavior: smooth && !reducedMotion() ? 'smooth' : 'auto', block: 'start' });
      el.focus({ preventScroll: true });
    };
    const onClick = e => {
      const a = e.target.closest('[data-act]');
      if (a) {
        if (a.dataset.act === 'ask') openAskClaude();
        else if (a.dataset.act === 'shortcuts') openShortcuts();
        return;
      }
      const c = e.target.closest('[data-copy]');
      if (c) { copyText(c.dataset.copy); return; }
      const j = e.target.closest('.ln-jump [data-s]');
      if (j) {
        e.preventDefault();
        try { history.replaceState(null, '', `#/learn?s=${j.dataset.s}`); } catch { /* sandboxed */ }
        jump(j.dataset.s);
      }
    };
    root.addEventListener('click', onClick);
    // ⌘ vs Ctrl: the server tells the real platform a moment after boot
    const off = bus.on('platform', () => {
      const keys = $('#ln-keys', root);
      if (!keys) return;
      const grid = $('.ln-keys-grid', keys);
      if (grid) grid.outerHTML = shortcutsHtml();
      const where = $('.ln-credits .subtle-row span', root);
      if (where) where.innerHTML = `Frontier <span class="mono">${esc(VERSION)}</span> on this ${platform.isMac ? 'Mac' : platform.isWindows ? 'PC' : 'computer'}`;
    });
    const s = route && route.query && route.query.s;
    if (s) requestAnimationFrame(() => jump(s, false));
    return () => { off(); root.removeEventListener('click', onClick); };
  },
  /** #/learn?s=book while already here */
  update(route) {
    const s = route && route.query && route.query.s;
    const id = s && SECTIONS[s];
    const el = id && document.getElementById(id);
    if (el) { el.scrollIntoView({ behavior: reducedMotion() ? 'auto' : 'smooth', block: 'start' }); el.focus({ preventScroll: true }); }
  },
};
