// FRONTIER STUDIO · main.js (foundation) — boot: shell.mount(), router.start(), poll.start()
import { router, ui, ApiError } from './core.js';
import { poll } from './data.js';
import * as shell from './shell.js';

shell.mount();
router.start();
poll.start();
// engine v6: measured render times + the 3D chip (v6/estimates.js); a missing file never stops the app
import('./v6/estimates.js').then(V6 => import('./draft.js').then(D => V6.wire({ featOn: D.featOn, setFeat: D.setFeat })))
  .catch(() => {});

// A click whose request failed and that nobody caught still says why — never a dead button.
const recent = new Map();
window.addEventListener('unhandledrejection', e => {
  const err = e.reason;
  if (!(err instanceof ApiError)) return;
  const key = err.message;
  const now = Date.now();
  if (now - (recent.get(key) || 0) < 5000) return;
  recent.set(key, now);
  ui.toast(err.message, { kind: 'err' });
});
