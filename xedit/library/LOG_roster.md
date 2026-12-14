# ROSTER family (library/roster.json, js/skills_roster.js) — LOG

Source: r13 sam__vfx 1946937034658201611 ("six poor vs privileged rappers… starting with 21 Savage"), studied in
frontier_refs/xedit/study/r13, replicated 1:1 as "Poor vs Privileged Dictators — starting with Stalin"
(frontier_refs/xedit/replicas/r13_dictators, LOG.md; ~/Movies/Frontier samples/X-EDIT/13_ROSTER_*). Generator: _src/roster.py.

## Templates (11)
list_intro (the whole r13 opening, 9.5-12.5 s) · crowd_rise · hook_title · camps_arrows · polaroid_lineup · versus_split ·
hero_name · alias_cards · colour_drain · string_board · red_drips. Options: eyes red/none + heads lit/dark (crowds),
lightning on/off (line-up), spot none/red (board print 3). Brand: display_font (title), accent (title line 2, lightning,
red arrow, eyes, UI cards), accent2 (green arrow); family default = Bebas Neue / Poppins / #E5141B / #5BFF2A on #07090A.

## What Robin fixed on the replica — now the defaults
- People are WHOLE figures, never cut by their photo's edge: assets.py completes a side-cut cut-out with xedit/finish.py
  (an AI edit of the SAME photo: outpainted shoulders/arms; a bust stays a bust) instead of dropping it.
- ROSTER cut-outs stand in COLOUR (assets.resolve sets req colour for family roster): an archival B&W/sepia figure is
  colourized (same photo, only colour, no added badges) — the colour drain then really drains colour.
- Villain crowds: bodies dark, heads lit (cold key + red rim), glowing red eyes ignite one by one (crowd heads/eyes).
- The cork board never holds still (cork_board drift 0.06 over its life); pins 118 px, strings 5 px, note 84 px at 20 cps.
- The hook title leaves with the smoke (smoke_dissolve tags include title) / fades when the camera carries it out.
- Collage pull-backs are DOLLIES (rs_pullback): `at` placements are dolly-relative, a zoom shrank the late prints.
- Hero framing face_h 0.355 / face_y 0.405 (the r13 hero's size); crowd auto layout: front pair, middle pair, back row.
- Sound names are the engine's (dlc.SFX_MAP): typewriter, reverse_whoosh, low_boom_tail, glitch, light_flare (added).

## Weak / known
- The wide crowd (list_intro, camps_arrows) is wider than the frame on purpose — dry flags edge figures; it is the pan.
- colour_drain ends on near-black (the defocus exit) — previews flag "mostly black" at the last 0.35 s.
- UI card faces use Poppins (not brand fonts); the name lower third is Patrick Hand (hand-lettered by design).
- Music: the reference drops the kick in on the B&W drain — put the music drop at colour_drain t0 + 0.4 s (the mixer's job).
