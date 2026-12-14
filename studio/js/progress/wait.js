// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · progress/wait.js — what a render waits for, and what to do about it (2026-10-21)
//
// A render that waits shows it instead of sitting at the same percent: the browser gate (room to start Chromium),
// the watchdog slowing or pausing it for memory or disk, a wait for disk room, a step that runs far longer than usual
// (make_video's step watch), a provider that hangs. guard.py registers each wait; /api/queue (running rows) and
// /api/status carry the most important one as `waiting`:
//   {kind: 'memory'|'disk'|'browser'|'claude'|'provider'|'lock'|'slow', text, sub, since (epoch s), hard, more}
// The Claude plan limit keeps its own banner (limit.js) and wins when both are there.
// Used by pages/progress.js (In Progress cards) and progress/theatre.js (the job theatre).
// ═══════════════════════════════════════════════════════════════════════════════════════════════

/** is there anything to say */
export const hasWait = w => !!(w && typeof w === 'object' && String(w.text || '').trim());

const SHORT = { memory: 'Low on memory', disk: 'Disk almost full', browser: 'Waiting for room', claude: 'Waiting for Claude',
  provider: 'Provider not answering', lock: 'Waiting for another render', slow: 'Taking longer than usual' };

/** the one line: "Waiting for room to start a browser (swap 14 GB, 6 GB of disk free) — at most 4 more min" */
export function waitText(w) {
  return hasWait(w) ? String(w.text).trim() : '';
}

/** the line under it: what to do, and that it goes on by itself; "+N more" when several waits are on */
export function waitSub(w) {
  if (!hasWait(w)) return '';
  const more = +w.more > 0 ? ` (+${+w.more} more)` : '';
  return `${String(w.sub || '').trim()}${more}`.trim();
}

/** a status pill's few words: "Low on memory", "Disk almost full · paused" */
export function waitShort(w) {
  if (!hasWait(w)) return '';
  const k = String(w.kind || 'slow');
  const base = SHORT[k] || 'Waiting';
  return w.hard && (k === 'memory' || k === 'disk') ? `${base} · paused` : base;
}

/** since when, as "for 12 min" ('' under a minute) */
export function waitFor(w, now = Date.now()) {
  const s = +(w && w.since);
  if (!(s > 0)) return '';
  const min = Math.floor((now / 1000 - s) / 60);
  return min >= 1 ? `for ${min} min` : '';
}
