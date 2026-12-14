// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/power.js (Frontier 6, plan item Q1) — will this computer stay awake?
// Before Create, when the video would render on this computer: GET /api/studio/power?eta=<minutes> (power.py — on
// battery, or a closing lid would put the Mac to sleep and Insomnia is not keeping it awake) becomes one warning
// callout in the composer, with "Render in the cloud" when the cloud toggle can take the video. Read-only: Frontier
// never changes a sleep setting. FRONTIER_FAST_POWERWARN=0 on the server: never a warning.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { api } from '../core.js';
import { poll } from '../data.js';
import * as D from '../draft.js';

const EVERY_MS = 60000;
const DISMISS_KEY = 'frontier.power.dismissed';      // the power state the warning was dismissed for (per browser)

function readDismissed() {
  try { return localStorage.getItem(DISMISS_KEY) || ''; } catch { return ''; }
}
function saveDismissed(v) {
  try { if (v) localStorage.setItem(DISMISS_KEY, v); else localStorage.removeItem(DISMISS_KEY); } catch { /* private window */ }
}

/**
 * mountPower(onChange) → { callout(), nudge(), dismiss(), stop() }.
 * onChange() runs when the warning appears, changes or goes; callout() is the item for the composer's callouts
 * (or null); nudge() after a draft change refetches when the render's ETA moved by 5 minutes or more. A dismiss holds
 * (localStorage, across page visits) until the power state — on AC, Insomnia, lid — changes.
 */
export function mountPower(onChange) {
  let st = null, eta = -1, timer = 0, debounceT = 0, inflight = false, dismissed = readDismissed(), farmAsked = false, alive = true;
  const etaNow = () => {
    try {
      if (!D.draft.ready || !D.channel()) return 0;
      return Math.round((D.estimate().renderMin || 0) * Math.max(1, D.titleLines().length));
    } catch { return 0; }
  };
  const kindOf = s => (s ? `${s.on_ac}|${s.sleep_disabled}|${s.lid_closed}` : '');
  async function load() {
    if (!alive || inflight || document.hidden) return;
    inflight = true;
    const want = etaNow();
    try {
      const d = await api(`/api/studio/power?eta=${encodeURIComponent(want)}`);
      if (!alive) return;
      const before = st && st.warning;
      st = d || null;
      eta = want;
      // the cloud fix needs to know whether the farm can take it: ask once (the farm loop only polls while it is on)
      if (st && st.warning && !D.draft.farm && !farmAsked) { farmAsked = true; poll.farmNow(); }
      if ((st && st.warning) !== before) onChange();
    } catch { /* a nicety: no answer, no banner */ } finally { inflight = false; }
  }
  timer = setInterval(load, EVERY_MS);
  const onVis = () => { if (!document.hidden) load(); };
  document.addEventListener('visibilitychange', onVis);
  load();
  return {
    nudge() {
      clearTimeout(debounceT);
      debounceT = setTimeout(() => { if (Math.abs(etaNow() - eta) >= 5) load(); }, 700);
    },
    callout() {
      if (!st || !st.warning || D.farmOn() || dismissed === kindOf(st)) return null;
      let fix = null;
      if (!D.farmBlocked()) {
        if (D.farmReady()) fix = { label: 'Render in the cloud', action: 'cloud' };
        else if (D.draft.farm && Array.isArray(D.draft.farm.checks)) fix = { label: 'Set up Cloud Render', href: '#/cloud' };
      }
      return { kind: 'warn', title: 'Keep this computer awake', text: st.warning, fix, dismiss: true, key: 'power' };
    },
    dismiss() { dismissed = kindOf(st); saveDismissed(dismissed); onChange(); },
    stop() {
      alive = false;
      clearInterval(timer);
      clearTimeout(debounceT);
      document.removeEventListener('visibilitychange', onVis);
    },
  };
}
