// device 'sfx_cue' (builder: final) — log kit sounds straight from the timeline, for beats whose device has no cue of
// its own (a ledger page turn, a DING when a written date lands, a THUD per red X of a ghost_family item).
// beat: {t, device:'sfx_cue', name:'DING', db:-10} or {t, device:'sfx_cue', cues:[{t, name, db}]} (t absolute).
// Names: the kit (ding shimmer whoosh air thud pop ticks comedy riser chime pencil paper stamp rip). Lead sounds
// (whoosh / air / riser) are logged at their START like every device; hits on the visual frame (the mixer adds +0.06).
export function create(beat, ctx) {
  const list = beat.cues || [{ t: beat.t, name: beat.name, db: beat.db }];
  for (const c of list) if (c && c.name) ctx.sfx(String(c.name), c.t ?? beat.t, c.db ?? -10);
  return { update() {}, dispose() {} };
}
