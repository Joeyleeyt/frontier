// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/spending.js (P6) — Spending (#/spending)
//   · Balances   GET /api/studio/balances[?fresh=1] (via data.getBalances): one card per provider with a number,
//                compact rows for keys that have no balance API, "no key" rows greyed with "Add key" → Models & Keys
//   · Spend      GET /api/studio/spending?days=N → totals, an inline-SVG bar chart by day (hover + arrow keys),
//                a per-video table (sortable, searchable, CSV), and the honest note: measured vs estimated
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, api, bus, router, ui, fmt, icon, debounce, reducedMotion } from '../core.js';
import { getBalances, balancesCached } from '../data.js';

const RANGES = [{ d: 30, label: '30 days' }, { d: 90, label: '90 days' }, { d: 365, label: '1 year' }];
const PART_LABEL = { voice: 'Voice', pictures: 'Pictures', footage: 'Footage', avatar: 'Presenter', other: 'Other' };
// the env var each balance row needs (the server's "why" names it too; this is the fallback)
const KEY_ENV = {
  wavespeed: 'WAVESPEED_API_KEY', kie: 'KIE_API_KEY', algrow: 'ALGROW_API_KEY', ai33: 'AI33_API_KEY', ai84: 'AI84_API_KEY', elevenlabs: 'ELEVENLABS_API_KEY',
  openlux: 'OPENLUX_API_KEY', runpod: 'RUNPOD_API_KEY', anthropic: 'ANTHROPIC_API_KEY', gemini: 'GEMINI_API_KEY',
  pexels: 'PEXELS_API_KEY', pixabay: 'PIXABAY_API_KEY', siray: 'SIRAY_API_KEY', epidemic: 'EPIDEMIC_API_KEY',
  r2: 'FARM_BUCKET_KEY_ID',
};
const PAGE_ROWS = 50;
const enc = s => encodeURIComponent(s);
const dayDate = iso => { const [y, m, d] = String(iso).split('-').map(Number); return new Date(y, (m || 1) - 1, d || 1); };
const dayShort = iso => dayDate(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
const dayLong = iso => dayDate(iso).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
const money = (v, approx = true) => (v === null || v === undefined) ? '—' : (+v === 0 ? '$0.00' : fmt.usd(v, { approx }));

let S = null;

// ── balances ───────────────────────────────────────────────────────────────────────────────────
function envFor(r) {
  const m = /\b([A-Z][A-Z0-9_]*_(?:API_KEY|KEY_ID|SECRET))\b/.exec(r.why || '');
  return (m && m[1]) || KEY_ENV[r.key] || '';
}
function isMain(r) {
  if (r.state === 'nokey') return false;
  if (typeof r.amount === 'number') return true;
  if (r.state !== 'info') return true;                       // ok / low / empty / error
  return r.key === 'claude' || r.key === 'r2';               // counting… / measuring… — a number is on its way
}
function balCardHtml(r) {
  const low = r.state === 'low' || r.state === 'empty';
  const hasNum = typeof r.amount === 'number';
  let val = r.text || '—', what = '';
  if (r.state === 'error') { val = 'Couldn’t check'; }
  else if (hasNum && r.measure === 'used') { val = fmt.usd(r.amount); what = r.key === 'claude' ? 'used today' : 'used'; }
  else if (hasNum && r.measure === 'stored') { what = 'stored'; }
  else if (hasNum) { what = 'left'; }
  const badge = r.state === 'empty' ? `<span class="badge err">${icon('alert', 12)}Empty</span>`
    : r.state === 'low' ? `<span class="badge err">${icon('alert', 12)}Low</span>`
      : r.state === 'error' ? `<span class="badge warn">${icon('alert-circle', 12)}Error</span>`
        : r.measure === 'used' ? '<span class="badge outline">Usage</span>'
          : r.measure === 'stored' ? '<span class="badge outline">Storage</span>'
            : r.state === 'ok' ? `<span class="badge ok">${icon('check', 12)}OK</span>` : '';
  const link = r.topup ? `<a class="sp-bal-link" href="${esc(r.topup)}" target="_blank" rel="noopener">${r.measure === 'left' ? 'Top up' : r.measure === 'used' ? 'See usage' : r.measure === 'stored' ? 'Dashboard' : 'Open'}${icon('arrow-up-right', 12)}</a>` : '';
  return `<article class="card sp-bal ${esc(r.state)}${low ? ' is-low' : ''}" data-key="${esc(r.key)}">
    <header class="sp-bal-head"><span class="sp-mono" aria-hidden="true">${esc((r.label || r.key || '?').trim().charAt(0).toUpperCase())}</span><h3>${esc(r.label)}</h3>${badge}</header>
    <div class="sp-bal-num"><span class="sp-bal-val mono ${hasNum || r.state === 'error' ? '' : 'pending'}">${esc(val)}</span>${what ? `<span class="sp-bal-what">${esc(what)}</span>` : ''}</div>
    ${r.sub ? `<p class="sp-bal-sub">${esc(r.sub)}</p>` : ''}
    ${r.why ? `<p class="sp-bal-why ${low ? 'low' : r.state === 'error' ? 'error' : ''}">${low || r.state === 'error' ? icon(low ? 'alert' : 'alert-circle', 14) : icon('info', 14)}<span>${esc(r.why)}</span></p>` : ''}
    ${link ? `<footer class="sp-bal-foot">${link}</footer>` : ''}
  </article>`;
}
function renderBalances() {
  const sec = $('.sp-balances', S.root);
  if (!sec) return;
  const grid = $('.sp-bal-grid', sec), more = $('.sp-bal-more', sec), upd = $('.sp-updated', sec);
  const data = S.bal;
  if (!data) {
    if (S.balErr) {
      grid.replaceChildren(h(`<div class="callout err sp-span">${icon('alert-circle', 18)}<div class="callout-body"><b>Couldn’t load the balances</b><p>${esc(S.balErr)}</p><p class="fix"><button type="button" class="link" data-act="bal-retry">Try again</button></p></div></div>`));
      more.innerHTML = '';
    } else {
      grid.innerHTML = Array.from({ length: 6 }, () => `<div class="card sp-bal sk" aria-hidden="true"><div class="sp-bal-head"><span class="skeleton sp-mono"></span><span class="skeleton sk-line" style="width:40%"></span></div><div class="skeleton sk-line" style="height:26px;width:52%;margin-top:14px"></div><div class="skeleton sk-line" style="width:80%;margin-top:12px"></div></div>`).join('');
      more.innerHTML = '';
    }
    upd.textContent = '';
    return;
  }
  const rows = data.rows || [];
  const main = rows.filter(isMain);
  const quiet = rows.filter(r => !isMain(r) && r.state !== 'nokey');
  const nokey = rows.filter(r => r.state === 'nokey');
  grid.innerHTML = main.length ? main.map(balCardHtml).join('') : '';
  if (!main.length) {
    grid.replaceChildren(ui.empty({ icon: 'wallet', title: 'No balances to show yet', text: 'Add a key for a service with a wallet — Algrow, WaveSpeed, kie.ai, ai33, ElevenLabs, OpenLux or RunPod — and what is left shows up here.', action: { label: 'Add a key', icon: 'key', href: '#/models?tab=keys' } }));
    grid.firstElementChild.classList.add('sp-span');
  }
  more.innerHTML = (quiet.length ? `<div class="sp-quiet"><h3 class="sp-sub-h">Keys without a balance</h3><ul class="sp-list">${quiet.map(r => `
      <li class="sp-li" ${r.why ? `data-tip="${esc(r.why)}"` : ''}>
        <span class="sp-mono sm" aria-hidden="true">${esc((r.label || '?').charAt(0).toUpperCase())}</span>
        <span class="sp-li-name">${esc(r.label)}</span>
        <span class="sp-li-val">${icon('check', 12)}<span>${esc(r.text || 'key set')}</span></span>
        <span class="sp-li-sub">${esc(r.sub || '')}</span>
        ${r.topup ? `<a class="sp-bal-link" href="${esc(r.topup)}" target="_blank" rel="noopener">Open${icon('arrow-up-right', 12)}</a>` : ''}
      </li>`).join('')}</ul></div>` : '')
    + (nokey.length ? `<div class="sp-quiet nokey"><h3 class="sp-sub-h">Not connected</h3><ul class="sp-list">${nokey.map(r => {
      const env = envFor(r);
      return `<li class="sp-li off">
        <span class="sp-mono sm" aria-hidden="true">${esc((r.label || '?').charAt(0).toUpperCase())}</span>
        <span class="sp-li-name">${esc(r.label)}</span>
        <span class="sp-li-val">${icon('minus', 12)}<span>${esc(r.text || 'no key')}</span></span>
        <span class="sp-li-sub">${env ? `<code class="code">${esc(env)}</code>` : ''}</span>
        <a class="btn xs" href="#/models?${env ? `key=${enc(env)}` : 'tab=keys'}">${icon('plus', 12)}<span>Add key</span></a>
      </li>`;
    }).join('')}</ul></div>` : '');
  const at = typeof data.at === 'number' ? data.at : Date.parse(data.at) / 1000;
  upd.textContent = isFinite(at) && at > 0 ? `updated ${fmt.ago(at)}` : '';
  upd.title = isFinite(at) && at > 0 ? new Date(at * 1000).toLocaleString() : '';
}
async function refreshBalances(fresh) {
  const my = S;
  const btn = $('.sp-balances [data-act=bal-refresh]', my.root);
  if (btn) { btn.classList.add('spinning'); btn.setAttribute('aria-busy', 'true'); }
  let bal = null, err = null;
  try { bal = await getBalances(fresh); } catch (e) { err = e.message || String(e); }
  if (my !== S) return;
  if (btn) { btn.classList.remove('spinning'); btn.removeAttribute('aria-busy'); }
  if (bal) {
    S.bal = bal; S.balErr = null;
    if (fresh) ui.toast('Balances refreshed', { kind: 'ok', timeout: 1600 });
  } else {
    S.balErr = err;
    if (fresh && S.bal) ui.toast('Couldn’t refresh the balances', { kind: 'warn', description: err });
  }
  renderBalances();
}

// ── spend: totals ──────────────────────────────────────────────────────────────────────────────
function countSince(rows, nDays) {
  const today = new Date(); today.setHours(0, 0, 0, 0);
  return rows.filter(r => {
    if (r.est_usd === null || r.est_usd === undefined) return false;
    const d = dayDate(r.date);
    return (today - d) / 86400000 < nDays;
  }).length;
}
function renderTotals() {
  const box = $('.sp-totals', S.root);
  if (!box) return;
  if (!S.data) {
    box.innerHTML = Array.from({ length: 4 }, () => '<div class="card sp-tile" aria-hidden="true"><div class="skeleton sk-line" style="width:46%"></div><div class="skeleton sk-line" style="height:28px;width:62%;margin-top:12px"></div><div class="skeleton sk-line" style="width:38%;margin-top:10px"></div></div>').join('');
    return;
  }
  const t = S.data.totals || {}, rows = S.data.rows || [];
  const tiles = [
    { k: 'today', label: 'Today', v: t.today, n: countSince(rows, 1) },
    { k: 'week', label: 'Last 7 days', v: t.week, n: countSince(rows, 7) },
    { k: 'month', label: 'Last 30 days', v: t.month, n: countSince(rows, 30) },
    { k: 'all', label: 'All time', v: t.all, n: null },
  ];
  box.innerHTML = tiles.map(x => `<div class="card sp-tile ${x.k === 'month' ? 'hl' : ''}">
    <span class="sp-tile-l">${esc(x.label)}</span>
    <span class="sp-tile-v mono">${esc(money(x.v))}</span>
    <span class="sp-tile-s">${x.n === null ? 'every video with a record' : `${fmt.plural(x.n, 'video')}`}</span>
  </div>`).join('');
}

// ── spend: the chart ───────────────────────────────────────────────────────────────────────────
function niceTicks(max) {
  if (!(max > 0)) return [0, 0.05, 0.1];
  const raw = max / 3, mag = Math.pow(10, Math.floor(Math.log10(raw))), n = raw / mag;
  const step = (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * mag;
  const out = [];
  for (let v = 0; v < max + step * 0.999; v += step) out.push(+v.toFixed(6));
  if (out.length < 2) out.push(step);
  return out;
}
function tickLabel(v, step) {
  const d = step < 0.01 ? 3 : step < 1 ? 2 : 0;
  return v === 0 ? '$0' : fmt.usd(v, d);
}
function videosByDay(rows) {
  const m = new Map();
  for (const r of rows) {
    if (r.est_usd === null || r.est_usd === undefined) continue;
    if (!m.has(r.date)) m.set(r.date, []);
    m.get(r.date).push(r);
  }
  return m;
}
function renderChart() {
  const card = $('.sp-chart-card', S.root);
  if (!card) return;
  const wrap = $('.sp-chart', card), sumEl = $('.sp-chart-sum', card);
  const inert = () => { wrap.removeAttribute('tabindex'); wrap.removeAttribute('role'); wrap.removeAttribute('aria-label'); wrap.removeAttribute('aria-roledescription'); };
  if (!S.data) {
    inert();
    wrap.innerHTML = '<div class="skeleton sp-chart-sk" aria-hidden="true"></div>';
    sumEl.textContent = '';
    return;
  }
  const days = (S.data.by_day || []).slice(-Math.min(S.days, 366));
  const total = days.reduce((a, d) => a + (+d.usd || 0), 0);
  const inRange = (S.data.rows || []).filter(r => r.est_usd !== null && r.est_usd !== undefined);
  sumEl.innerHTML = inRange.length
    ? `<b class="mono">${esc(money(total))}</b> over ${fmt.plural(inRange.length, 'video')} · <span class="mono">${esc(money(total / inRange.length))}</span> a video on average`
    : '';
  if (!days.length || total <= 0) {
    inert();
    wrap.replaceChildren(h(`<div class="sp-chart-empty">${icon('chart', 22)}<div><b>Nothing spent in the last ${esc(rangeLabel())}</b><p>Each video Frontier makes from now on is counted here from its own record of what went into it.</p></div></div>`));
    return;
  }
  const W = Math.max(280, Math.round(wrap.clientWidth || 640)), H = W < 520 ? 180 : 220;
  const padL = 48, padR = 8, padT = 12, padB = 28;
  const iw = W - padL - padR, ih = H - padT - padB, n = days.length;
  const max = Math.max(...days.map(d => +d.usd || 0));
  const ticks = niceTicks(max), top = ticks[ticks.length - 1] || 1, step = ticks[1] - ticks[0];
  const bw = iw / n, barW = Math.max(1.5, Math.min(22, bw * (n > 120 ? 0.82 : 0.66)));
  const y = v => padT + ih - (v / top) * ih;
  const grid = ticks.map(t => `<g class="sp-gy"><line x1="${padL}" x2="${W - padR}" y1="${y(t).toFixed(1)}" y2="${y(t).toFixed(1)}"/><text x="${padL - 8}" y="${(y(t) + 4).toFixed(1)}" text-anchor="end">${esc(tickLabel(t, step))}</text></g>`).join('');
  const k = Math.max(1, Math.ceil(64 / bw));
  const xl = days.map((d, i) => ((n - 1 - i) % k === 0) ? `<text x="${(padL + i * bw + bw / 2).toFixed(1)}" y="${H - 8}" text-anchor="middle">${esc(dayShort(d.date))}</text>` : '').join('');
  const bars = days.map((d, i) => {
    const v = +d.usd || 0, x = padL + i * bw + (bw - barW) / 2;
    if (v <= 0) return `<rect class="sp-zero" x="${x.toFixed(1)}" y="${(padT + ih - 2).toFixed(1)}" width="${barW.toFixed(1)}" height="2" rx="1" data-i="${i}"/>`;
    const hgt = Math.max(3, (v / top) * ih);
    return `<rect class="sp-bar" x="${x.toFixed(1)}" y="${(padT + ih - hgt).toFixed(1)}" width="${barW.toFixed(1)}" height="${hgt.toFixed(1)}" rx="${Math.min(3, barW / 2).toFixed(1)}" data-i="${i}"/>`;
  }).join('');
  const peak = days.reduce((a, d) => (+d.usd > +a.usd ? d : a), days[0]);
  const label = `Estimated spend by day over the last ${rangeLabel()}: ${money(total)} in total; the most on ${dayLong(peak.date)}, ${money(peak.usd)}. Use the arrow keys to read each day, Enter to open it.`;
  wrap.tabIndex = 0;
  wrap.setAttribute('role', 'group');
  wrap.setAttribute('aria-roledescription', 'chart');
  wrap.setAttribute('aria-label', label);
  wrap.innerHTML = `<svg class="sp-svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">
      <defs><linearGradient id="sp-grad" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="sp-stop-a"/><stop offset="1" class="sp-stop-b"/></linearGradient></defs>
      ${grid}
      <line class="sp-axis" x1="${padL}" x2="${W - padR}" y1="${padT + ih}" y2="${padT + ih}"/>
      <rect class="sp-hl" x="0" y="${padT}" width="${bw.toFixed(1)}" height="${ih}" rx="4" opacity="0"/>
      <g class="sp-bars">${bars}</g>
      <g class="sp-gx">${xl}</g>
    </svg>
    <div class="sp-tip" role="presentation" hidden></div>
    <span class="sr-only sp-live" aria-live="polite"></span>`;
  const svg = $('svg', wrap), tip = $('.sp-tip', wrap), hl = $('.sp-hl', wrap), live = $('.sp-live', wrap);
  const vids = videosByDay(S.data.rows || []);
  const show = (i, announce) => {
    if (i < 0 || i >= n) { hide(); return; }
    S.chartActive = i;
    const d = days[i], list = vids.get(d.date) || [];
    hl.setAttribute('x', (padL + i * bw).toFixed(1));
    hl.setAttribute('opacity', '1');
    svg.classList.add('has-on');
    $$('.sp-bar.on, .sp-zero.on', svg).forEach(b => b.classList.remove('on'));
    $(`[data-i="${i}"]`, svg)?.classList.add('on');
    const titles = list.slice(0, 3).map(r => `<li><span class="sp-tip-t">${esc(r.title)}</span><span class="mono">${esc(money(r.est_usd))}</span></li>`).join('');
    tip.innerHTML = `<b>${esc(dayLong(d.date))}</b><span class="sp-tip-v mono">${esc(money(d.usd))}</span>${list.length ? `<ul>${titles}</ul>${list.length > 3 ? `<small>+ ${list.length - 3} more</small>` : ''}` : '<small>No video that day</small>'}`;
    tip.hidden = false;
    const cx = padL + i * bw + bw / 2;
    const tw = tip.offsetWidth, th = tip.offsetHeight;
    let left = cx - tw / 2;
    left = Math.max(4, Math.min(W - tw - 4, left));
    const barTop = y(+d.usd || 0);
    let topPx = barTop - th - 10;
    if (topPx < 0) topPx = Math.min(H - th, barTop + 10);
    tip.style.transform = `translate(${Math.round(left)}px, ${Math.round(topPx)}px)`;
    if (announce) live.textContent = `${dayLong(d.date)}: ${money(d.usd)}${list.length ? `, ${fmt.plural(list.length, 'video')}` : ''}`;
  };
  const hide = () => {
    S.chartActive = -1;
    tip.hidden = true;
    hl.setAttribute('opacity', '0');
    svg.classList.remove('has-on');
    $$('.sp-bar.on, .sp-zero.on', svg).forEach(b => b.classList.remove('on'));
  };
  const idxAt = e => {
    const r = svg.getBoundingClientRect();
    const x = (e.clientX - r.left) * (W / r.width);
    return Math.floor((x - padL) / bw);
  };
  svg.addEventListener('pointermove', e => { const i = idxAt(e); if (i >= 0 && i < n) show(i, false); else hide(); });
  svg.addEventListener('pointerleave', () => { if (document.activeElement !== wrap) hide(); });
  // a day with one video opens it; a day with several (or one that stopped part-way) filters the table to that day
  const openDay = i => {
    const list = i >= 0 && i < n ? vids.get(days[i].date) || [] : [];
    if (list.length === 1 && rowPath(list[0])) router.go(rowPath(list[0]));
    else if (list.length) {
      S.q = days[i].date; S.showAll = true;
      const s = $('.sp-search input', S.root);
      if (s) s.value = S.q;
      renderTable();
      $('.sp-table-card', S.root)?.scrollIntoView({ behavior: reducedMotion() ? 'auto' : 'smooth', block: 'start' });
    }
  };
  svg.addEventListener('click', e => openDay(idxAt(e)));
  wrap.onkeydown = e => {
    let i = S.chartActive >= 0 ? S.chartActive : -1;
    if (e.key === 'ArrowRight') i = i < 0 ? n - 1 : Math.min(n - 1, i + 1);
    else if (e.key === 'ArrowLeft') i = i < 0 ? n - 1 : Math.max(0, i - 1);
    else if (e.key === 'Home') i = 0;
    else if (e.key === 'End') i = n - 1;
    else if (e.key === 'Escape' && S.chartActive >= 0) { e.preventDefault(); e.stopPropagation(); hide(); return; }
    else if ((e.key === 'Enter' || e.key === ' ') && S.chartActive >= 0) { e.preventDefault(); openDay(S.chartActive); return; }
    else return;
    e.preventDefault();
    show(i, true);
  };
  wrap.onblur = () => hide();
  if (S.chartActive >= 0 && S.chartActive < n && document.activeElement === wrap) show(S.chartActive, false);
}
const rangeLabel = () => (RANGES.find(r => r.d === S.days) || RANGES[1]).label;

// ── spend: per-video table ─────────────────────────────────────────────────────────────────────
function sortRows(rows) {
  const { key, dir } = S.sort;
  const val = r => key === 'cost' ? r.est_usd : key === 'minutes' ? r.minutes : key === 'title' ? String(r.title || '').toLowerCase() : (r.ts || 0);
  return [...rows].sort((a, b) => {
    const va = val(a), vb = val(b);
    const na = va === null || va === undefined, nb = vb === null || vb === undefined;
    if (na && nb) return (b.ts || 0) - (a.ts || 0);
    if (na) return 1;                       // unknowns last, whichever way
    if (nb) return -1;
    if (va < vb) return -dir;
    if (va > vb) return dir;
    return (b.ts || 0) - (a.ts || 0);
  });
}
function partsHtml(r) {
  const parts = r.parts || {}, basis = r.basis || {};
  const list = Object.keys(PART_LABEL).filter(k => typeof parts[k] === 'number' && parts[k] > 0);
  if (!list.length) return '<span class="subtle">—</span>';
  return `<ul class="sp-parts">${list.map(k => {
    const measured = basis[k] === 'measured';
    return `<li class="${measured ? 'measured' : ''}" ${measured ? `data-tip="${esc(k === 'avatar' ? 'Recorded while it rendered: each presenter clip’s real length × its service’s price (avatar*.json)' : 'Recorded while it rendered')}"` : ''}>${esc(PART_LABEL[k])} <span class="mono">${esc(fmt.usd(parts[k]))}</span>${measured ? `${icon('check', 11)}<span class="sr-only"> measured</span>` : ''}</li>`;
  }).join('')}</ul>`;
}
function claudeTip(r) {
  const m = r.measured || {};
  const bits = [];
  if (typeof m.threed_usd === 'number') bits.push(`3D direction ${fmt.usd(m.threed_usd)} (threed usage.json)`);
  if (typeof m.folio_usd === 'number') bits.push(`FOLIO ${fmt.usd(m.folio_usd)} (folio/cost.json)`);
  if (typeof m.claude_usd === 'number') bits.push(`style learning ${fmt.usd(m.claude_usd)} (reflearn/learn.json)`);
  return `Measured Claude work at API-equivalent prices — not added to the totals; on a Claude Code plan it is part of your subscription.${bits.length ? '\n' + bits.join('\n') : ''}`;
}
function costCell(r) {
  if (r.est_usd === null || r.est_usd === undefined) {
    const why = r.has_spec === false ? 'No run_spec.json — this video was made before Frontier kept a record of what went into it.' : 'No length recorded, so there is nothing to estimate from.';
    return `<span class="subtle" data-tip="${esc(why)}">—</span>`;
  }
  const measuredOnly = r.basis && Object.values(r.basis).every(b => b === 'measured');
  return `<span class="mono sp-cost">${esc(measuredOnly ? fmt.usd(r.est_usd) : money(r.est_usd))}</span>${measuredOnly ? '<span class="sp-cost-note">measured</span>' : ''}`;
}
/** where a row's video lives: a finished one in All Projects, one rendering now in its job theatre; a run that
    stopped part-way has no video to open ('') */
function rowPath(r) {
  if (!r || !r.slug) return '';
  if (r.state === 'running') return `/progress/${enc(r.slug)}`;
  return r.state === 'unfinished' ? '' : `/projects/${enc(r.slug)}`;
}
function stateBadge(r) {
  if (r.state === 'running') return '<span class="status run"><i class="dot"></i>Rendering</span>';
  if (r.state === 'unfinished') return `<span class="badge warn" data-tip="It stopped before the final video — only what was measured counts.">${icon('alert', 12)}Stopped part-way</span>`;
  return '';
}
function renderTable() {
  const card = $('.sp-table-card', S.root);
  if (!card) return;
  const body = $('.sp-table-body', card), tools = $('.sp-table-tools', card);
  if (!S.data) { body.replaceChildren(ui.skeleton('row', 5)); tools.hidden = true; return; }
  const all = S.data.rows || [];
  tools.hidden = all.length === 0;
  $('.sp-search', card).hidden = all.length <= 8 && !S.q;
  $('.sp-count', card).textContent = all.length ? fmt.plural(all.length, 'video') : '';
  if (!all.length) {
    body.replaceChildren(ui.empty({ icon: 'receipt', title: `No videos in the last ${rangeLabel()}`, text: 'A finished video shows up here with what went into it and what that cost.', action: { label: 'Make a video', icon: 'plus', href: '#/' } }));
    return;
  }
  const q = S.q.trim().toLowerCase();
  const filtered = q ? all.filter(r => `${r.title} ${r.style_label || ''} ${r.style || ''} ${r.date}`.toLowerCase().includes(q)) : all;
  const rows = sortRows(filtered);
  const shown = S.showAll ? rows : rows.slice(0, PAGE_ROWS);
  const hasClaude = all.some(r => typeof r.claude_api_usd === 'number' && r.claude_api_usd > 0);
  const th = (key, label, cls = '') => {
    const on = S.sort.key === key;
    const dir = on ? (S.sort.dir > 0 ? 'ascending' : 'descending') : 'none';
    return `<th scope="col" class="${cls}" aria-sort="${dir}"><button type="button" class="sp-sort ${on ? 'on' : ''}" data-sort="${key}">${esc(label)}${icon(on ? (S.sort.dir > 0 ? 'arrow-up' : 'arrow-down') : 'chevrons-up-down', 12)}</button></th>`;
  };
  if (!rows.length) {
    body.replaceChildren(ui.empty({ icon: 'search', title: 'Nothing matches', text: `No video in this range matches “${S.q}”.`, action: { label: 'Clear the search', fn: () => { S.q = ''; const s = $('.sp-search input', S.root); if (s) s.value = ''; renderTable(); } } }));
    body.firstElementChild.classList.add('compact');
    return;
  }
  body.innerHTML = `<table class="sp-table ${hasClaude ? 'with-claude' : ''}">
    <caption class="sr-only">What each video cost — estimates, with measured parts marked</caption>
    <thead><tr>${th('title', 'Video', 'c-title')}${th('date', 'Made', 'c-date')}${th('minutes', 'Length', 'c-num')}${th('cost', '≈ Cost', 'c-num')}<th scope="col" class="c-parts">What it was</th>${hasClaude ? '<th scope="col" class="c-num c-claude"><span data-tip="Claude work Frontier measured (3D direction, FOLIO, style learning) at API-equivalent prices — not in the totals">Claude (API)</span></th>' : ''}</tr></thead>
    <tbody>${shown.map(r => `<tr data-slug="${esc(r.slug)}">
      <td class="c-title">${rowPath(r) ? `<a class="sp-title" href="#${rowPath(r)}">${esc(r.title || r.slug)}</a>` : `<span class="sp-title">${esc(r.title || r.slug)}</span>`}<span class="sp-style">${esc(r.style_label || r.style || '')}${stateBadge(r) ? ' ' + stateBadge(r) : ''}</span></td>
      <td class="c-date" data-label="Made"><span title="${esc(dayLong(r.date))}">${esc(r.ts ? fmt.ago(r.ts) : dayShort(r.date))}</span></td>
      <td class="c-num" data-label="Length"><span class="mono">${r.minutes ? esc(fmt.mins(r.minutes)) : '—'}</span></td>
      <td class="c-num" data-label="≈ Cost">${costCell(r)}</td>
      <td class="c-parts" data-label="What it was">${partsHtml(r)}</td>
      ${hasClaude ? `<td class="c-num c-claude" data-label="Claude (API)">${typeof r.claude_api_usd === 'number' && r.claude_api_usd > 0 ? `<span class="mono" data-tip="${esc(claudeTip(r))}">${esc(fmt.usd(r.claude_api_usd))}</span>` : '<span class="subtle">—</span>'}</td>` : ''}
    </tr>`).join('')}</tbody>
  </table>
  ${rows.length > shown.length ? `<div class="sp-more"><button type="button" class="btn sm" data-act="show-all">Show all ${fmt.num(rows.length)}</button></div>` : ''}`;
  for (const b of $$('.sp-sort', body)) {
    b.addEventListener('click', () => {
      const k = b.dataset.sort;
      if (S.sort.key === k) S.sort.dir = -S.sort.dir;
      else S.sort = { key: k, dir: k === 'title' ? 1 : -1 };
      ls.set('fs.spendSort', S.sort);
      renderTable();
      $(`.sp-sort[data-sort="${k}"]`, S.root)?.focus();
    });
  }
  $('[data-act=show-all]', body)?.addEventListener('click', () => { S.showAll = true; renderTable(); });
}

function csvOf(rows) {
  const q = v => {
    let s = v === null || v === undefined ? '' : String(v);
    if (typeof v === 'string' && /^[=+\-@\t\r]/.test(s)) s = `'${s}`;          // a title is text, never a spreadsheet formula
    return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const head = ['date', 'title', 'style', 'minutes', 'est_usd', 'voice', 'pictures', 'footage', 'presenter', 'other', 'presenter_measured', 'claude_api_usd', 'state', 'slug'];
  const lines = [head.join(',')];
  for (const r of rows) {
    const p = r.parts || {};
    lines.push([r.date, r.title, r.style_label || r.style, r.minutes, r.est_usd, p.voice, p.pictures, p.footage, p.avatar, p.other,
      (r.basis || {}).avatar === 'measured' ? 'yes' : '', r.claude_api_usd, r.state, r.slug].map(q).join(','));
  }
  return lines.join('\n') + '\n';
}
function downloadCsv() {
  const rows = sortRows(S.data.rows || []);
  const blob = new Blob([csvOf(rows)], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = h(`<a href="${url}" download="frontier-spending-${new Date().toISOString().slice(0, 10)}-${S.days}d.csv" hidden></a>`);
  document.body.append(a);
  a.click();
  setTimeout(() => { a.remove(); URL.revokeObjectURL(url); }, 1000);
}

// ── honest note ────────────────────────────────────────────────────────────────────────────────
function renderNote() {
  const box = $('.sp-honest', S.root);
  if (!box) return;
  const d = S.data;
  if (!d) { box.hidden = true; return; }
  box.hidden = false;
  const p = d.prices || {};
  const priced = [
    p.voice_note ? `voice: ${p.voice_note}` : typeof p.voice_per_min === 'number' ? `voice ${fmt.usd(p.voice_per_min, p.voice_per_min < 0.1 ? 3 : 2, { approx: true })} a minute` : '',
    typeof p.picture === 'number' ? `a picture ${fmt.usd(p.picture, 3, { approx: true })}` : '',
  ].filter(Boolean).join(' · ');
  box.innerHTML = `${icon('info', 18)}<div class="callout-body">
    <b>How these numbers are made</b>
    <p>${esc(d.note || 'Estimates from Frontier’s own price table; your providers’ dashboards have the exact bill.')}</p>
    <ul class="sp-legend">
      <li><span class="sp-lg est mono">≈ $</span><span>estimated: the video’s recorded ingredients × today’s prices${priced ? ` — ${esc(priced)}` : ''}</span></li>
      <li><span class="sp-lg meas">${icon('check', 11)}measured</span><span>recorded while it rendered — each presenter clip’s real length × its service’s price, from its avatar files</span></li>
      <li><span class="sp-lg api mono">Claude (API)</span><span>3D direction, FOLIO and style learning at API-equivalent prices, from their usage files — shown per video, never added to the totals</span></li>
    </ul>
  </div>`;
}

// ── loading ────────────────────────────────────────────────────────────────────────────────────
async function loadSpend({ quiet = false } = {}) {
  const my = S;
  if (S.ctl) S.ctl.abort();
  const ctl = S.ctl = new AbortController();
  if (!quiet || !S.data) { S.data = null; S.err = null; S.chartActive = -1; renderSpend(); }
  try {
    const d = await api(`/api/studio/spending?days=${S.days}`, { signal: ctl.signal });
    if (my !== S || ctl.signal.aborted) return;
    S.data = { rows: Array.isArray(d.rows) ? d.rows : [], totals: d.totals || {}, by_day: Array.isArray(d.by_day) ? d.by_day : [], note: d.note || '', prices: d.prices || {}, days: d.days || S.days };
  } catch (e) {
    if (e && e.name === 'AbortError') return;
    if (my !== S) return;
    if (quiet && S.data) return;                     // a quiet refresh that failed keeps what is on screen
    S.err = e;
  }
  renderSpend();
}
function renderSpend() {
  const err = $('.sp-spend-err', S.root);
  if (S.err) {
    err.hidden = false;
    err.innerHTML = `<div class="callout err">${icon('alert-circle', 18)}<div class="callout-body"><b>Couldn’t add up the spending</b><p>${esc(S.err.message || String(S.err))}</p><p class="fix"><button type="button" class="link" data-act="spend-retry">Try again</button></p></div></div>`;
    $('.sp-spend-body', S.root).hidden = true;
    return;
  }
  err.hidden = true; err.innerHTML = '';
  $('.sp-spend-body', S.root).hidden = false;
  renderTotals();
  renderChart();
  renderTable();
  renderNote();
}

// ── page ───────────────────────────────────────────────────────────────────────────────────────
export default {
  id: 'spending',
  title: 'Spending',
  icon: 'wallet',
  render(root) {
    const savedDays = +ls.raw('fs.spendDays', '90');
    const sort = ls.get('fs.spendSort', null);
    const my = S = {
      root, days: RANGES.some(r => r.d === savedDays) ? savedDays : 90,
      bal: balancesCached(), balErr: null, data: null, err: null, ctl: null, offs: [], ro: null,
      sort: sort && ['date', 'cost', 'minutes', 'title'].includes(sort.key) && (sort.dir === 1 || sort.dir === -1) ? sort : { key: 'date', dir: -1 },
      q: '', showAll: false, chartActive: -1,
    };
    root.innerHTML = `<div class="page sp-page">
      <header class="page-head">
        <div class="ph-icon">${icon('wallet', 20)}</div>
        <div class="ph-text"><h1>Spending</h1><p>What is left on each service, and what your videos cost to make.</p></div>
        <div class="ph-actions"><a class="btn ghost sm" href="#/models?tab=keys">${icon('key', 16)}<span>Keys</span></a></div>
      </header>

      <section class="sp-sec sp-balances" aria-labelledby="sp-bal-h">
        <div class="section-head sp-head">
          <h2 id="sp-bal-h">Balances</h2><span class="sp-updated"></span>
          <span class="spacer"></span>
          <button type="button" class="btn ghost sm sp-refresh" data-act="bal-refresh" data-tip="Ask every service again (skips the 60-second cache)">${icon('refresh', 16)}<span>Refresh</span></button>
        </div>
        <div class="sp-bal-grid"></div>
        <div class="sp-bal-more"></div>
      </section>

      <section class="sp-sec sp-spend" aria-labelledby="sp-spend-h">
        <div class="section-head sp-head">
          <h2 id="sp-spend-h">What your videos cost</h2>
          <span class="spacer"></span>
          <div class="seg" role="group" aria-label="Range">${RANGES.map(r => `<button type="button" data-days="${r.d}" aria-pressed="${r.d === S.days}">${esc(r.label)}</button>`).join('')}</div>
        </div>
        <div class="sp-spend-err" hidden></div>
        <div class="sp-spend-body">
          <div class="sp-totals"></div>
          <div class="card sp-chart-card">
            <div class="sp-card-head"><h3>By day</h3><span class="sp-chart-sum"></span><span class="sp-unit">≈ US$, estimated</span></div>
            <div class="sp-chart"></div>
          </div>
          <div class="card sp-table-card">
            <div class="sp-card-head">
              <h3>Per video</h3><span class="sp-count"></span><span class="spacer"></span>
              <div class="sp-table-tools" hidden>
                <label class="search sp-search" hidden>${icon('search', 16)}<input type="search" placeholder="Search titles, styles, dates" aria-label="Search the videos"></label>
                <button type="button" class="btn ghost sm" data-act="csv" data-tip="Download this table as a spreadsheet (CSV)">${icon('download', 16)}<span>CSV</span></button>
              </div>
            </div>
            <div class="sp-table-body"></div>
          </div>
          <div class="callout info sp-honest" hidden></div>
        </div>
      </section>
    </div>`;

    root.addEventListener('click', e => {
      const t = e.target.closest('[data-act]');
      if (!t) return;
      const a = t.dataset.act;
      if (a === 'bal-refresh') refreshBalances(true);
      else if (a === 'bal-retry') { S.balErr = null; renderBalances(); refreshBalances(false); }
      else if (a === 'spend-retry') loadSpend();
      else if (a === 'csv' && S.data) downloadCsv();
    });
    for (const b of $$('.sp-spend .seg [data-days]', root)) {
      b.addEventListener('click', () => {
        const d = +b.dataset.days;
        if (d === S.days) return;
        S.days = d; S.showAll = false;
        ls.setRaw('fs.spendDays', String(d));
        $$('.sp-spend .seg [data-days]', root).forEach(x => x.setAttribute('aria-pressed', String(+x.dataset.days === d)));
        loadSpend();
      });
    }
    const search = $('.sp-search input', root);
    const onSearch = debounce(() => { S.q = search.value; S.showAll = false; renderTable(); }, 160);
    search.addEventListener('input', onSearch);
    search.addEventListener('keydown', e => { if (e.key === 'Escape' && search.value) { e.preventDefault(); e.stopPropagation(); search.value = ''; S.q = ''; renderTable(); } });

    my.offs.push(bus.on('balances', b => { if (my !== S) return; S.bal = b; S.balErr = null; renderBalances(); }));
    my.offs.push(bus.on('balances-loading', on => {
      if (my !== S) return;
      const b = $('.sp-balances [data-act=bal-refresh]', root);
      if (b) b.classList.toggle('spinning', !!on);
    }));
    // a finished video changes the totals
    my.offs.push(bus.on('job-done', () => { if (my === S) setTimeout(() => { if (my === S) loadSpend({ quiet: true }); }, 1500); }));

    // the chart follows its box
    let raf = 0;
    if (typeof ResizeObserver !== 'undefined') {
      let lastW = 0;
      my.ro = new ResizeObserver(entries => {
        const w = Math.round(entries[0].contentRect.width);
        if (Math.abs(w - lastW) < 2) return;
        lastW = w;
        cancelAnimationFrame(raf);
        raf = requestAnimationFrame(() => { if (my === S && S.data) renderChart(); });
      });
      my.ro.observe($('.sp-chart', root));
    }

    renderBalances();
    if (!S.bal) refreshBalances(false);
    loadSpend();

    return () => {
      cancelAnimationFrame(raf);
      if (my.ro) my.ro.disconnect();
      if (my.ctl) my.ctl.abort();
      onSearch.cancel();
      my.offs.forEach(off => { try { off(); } catch { /* ignore */ } });
      if (S === my) S = null;
    };
  },
};
