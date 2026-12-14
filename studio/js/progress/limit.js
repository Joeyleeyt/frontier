// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · progress/limit.js — a render waiting for your Claude plan's limit, said the same way everywhere
//
// Token diet (2026-10-12): when Claude Code answers "You've hit your session limit · resets 3:45pm", make_video waits
// for the reset instead of failing or paying the API, and writes <job>/claude_limit.json while it waits. /api/queue
// (running rows) and /api/status carry it as `claude_limit`:
//   {waiting, gave_up, stop, what, family, until, next, since, deadline, text, sub, msg}   (times: epoch seconds)
// The clock time is this browser's local time from the epoch; the server's own text is the fallback.
// Used by pages/progress.js (In Progress cards), progress/theatre.js (the job theatre) and composer/recent.js (Home).
// ═══════════════════════════════════════════════════════════════════════════════════════════════

const pad = n => String(n).padStart(2, '0');
const WHAT = { session: 'session', weekly: 'weekly', opus: 'Opus', sonnet: 'Sonnet', fable: 'Fable', '5-hour': '5-hour',
  'five-hour': '5-hour', daily: 'daily', usage: 'usage', spend: 'spend', budget: 'shared budget' };

/** "15:45" today, "Tue, Oct 14 09:00" on another day; '' without a time */
export function clockOf(epoch, now = Date.now()) {
  const t = +epoch;
  if (!(t > 0)) return '';
  const d = new Date(t * 1000), n = new Date(now);
  const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  if (d.toDateString() === n.toDateString()) return hm;
  try { return `${d.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })} ${hm}`; } catch { return hm; }
}

/** is there anything to say (a wait, or a wait given up) */
export const hasLimit = lim => !!(lim && typeof lim === 'object' && (lim.waiting || lim.gave_up));

/** the one line: "Waiting for your Claude limit to reset at 15:45" */
export function limitText(lim, now = Date.now()) {
  if (!hasLimit(lim)) return '';
  if (lim.gave_up) return lim.text || 'Your Claude plan’s limit is still hit — Frontier stopped waiting';
  const at = +lim.until > 0 && lim.until * 1000 > now - 60000 ? clockOf(lim.until, now) : '';
  return at ? `Waiting for your Claude limit to reset at ${at}` : 'Waiting for your Claude limit to reset';
}

/** the line under it: which limit, when Frontier checks again, that nothing goes to the paid API */
export function limitSub(lim, now = Date.now()) {
  if (!hasLimit(lim)) return '';
  if (lim.gave_up) return lim.sub || '';
  const name = WHAT[String(lim.what || 'usage').toLowerCase()] || String(lim.what || 'usage');
  const next = +lim.next > 0 && lim.next * 1000 > now - 60000 ? clockOf(lim.next, now) : '';
  return `Your plan’s ${name} limit is hit. Frontier ${next ? `checks again at ${next} and ` : ''}goes on by itself — nothing is sent to the paid API.`;
}

/** a status pill's few words: "Waiting for Claude · 15:45" */
export function limitShort(lim, now = Date.now()) {
  if (!hasLimit(lim)) return '';
  if (lim.gave_up) return 'Claude limit hit';
  const at = +lim.until > 0 && lim.until * 1000 > now - 60000 ? clockOf(lim.until, now) : '';
  return at ? `Waiting for Claude · ${at}` : 'Waiting for Claude';
}
