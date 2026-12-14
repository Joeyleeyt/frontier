# QUEST — the 2D game HUD

The HUD is drawn over the finished video (the 3D part is rendered without it): level badge + rank + XP bar (top-left),
stat bars + quest cards (top-right), item hotbar (bottom-centre), and the event overlays — level-up card, rank title,
item toast, unlock plate, boss bar, achievement, area banner. Layout = REPORT.md §3 (1080p px), measured off the
reference frames in `/Volumes/T7/frontier-learn/vgame_ref/frames/`.

## Files
- `assets/kits/quest_hud.js` — canvas-2D renderer. `drawHUD(ctx, game, t, W, H)`, `hudSig(game, t, W, H)`,
  `QuestHUD.drawIcon(ctx, name, cx, cy, size)`, `QuestHUD.ICON_NAMES`. Any W×H (scaled from 1920×1080, centred).
  One state builder (`state()`, all numbers quantised) feeds both the painter and the signature, so equal signatures
  are equal pictures.
- `quest_hud.py` — `render_overlay`, `overlay`, `sounds`, `cues`, CLI (below).
- `assets/sfx/quest/*.wav` — 16 synthesised SFX (no recordings, nothing to license).
- `learned/quest/game_example.json` — the timeline by example (the reference video re-timed).

## Python API
```python
import quest_hud
concat = quest_hud.render_overlay(game, dur, job / "quest" / "hud", w=1920, h=1080, fps=30, log=log)  # -> hud.ffconcat
ok = quest_hud.overlay(video, concat, out, log=log)       # False if ffmpeg failed or the length is off by > 0.25 s
rows = quest_hud.cues(game)                               # [[t, "file:sfx/quest/x.wav", dB, "quest"], …] → job/motion/overlay_cues.json
quest_hud.sounds()                                        # makes assets/sfx/quest/*.wav once (force=True remakes)
```
- `render_overlay` opens ONE Chromium (`--disable-gpu`) with ONE page, computes every frame's signature in one
  `evaluate`, draws only frames whose signature changed (canvas → PNG, transparent) and writes `hud.ffconcat`
  (`file` + `option framerate <fps>` + `duration` per drawn frame, last file repeated — `option framerate` makes the
  concat demuxer's timestamps exact; without it they round to 1/25 s). It also writes `hud_stats.json`. The caller
  deletes the PNG folder after `overlay`.
- Machine: waits for `kern.memorystatus_level` ≥ 40 (≥ 45 when light) and ≥ 20 GB free on /, then takes
  `~/pharos3d/gpulock.py` (skipped when a parent holds it, `FRONTIER_GPU_LOCK_HELD=1`, or `light=True` /
  `QUEST_HUD_LIGHT=1`), then Frontier's browser doorway `motion._PW_START`.
- `overlay`: concat demuxer as 2nd input; the RGBA frames are converted with the BT.709 matrix and overlaid at 4:4:4
  (`overlay=0:0:format=yuv444`), then yuv420p, libx264 crf 18, bt709 tags, audio copied, `-t` = input length, and the
  output length is checked.
- `cues` gains are added to the look's `sfx_db` (−19) by sfx.mix; they sit at −10 (level-up, boss) … −18 (ticks).

## The timeline (`job/quest/game.json`)
```
dur, lang ("en"/"cs"/"pl"/"de"… → thousands separator , / space / .), slots (hotbar size, default 6)
ui: level, xp, final, new_item, unlocked, locked, quest_done, achievement, new_area, thousands   (English defaults)
stats: [{id, label, icon, color, max=10, danger?}]       3 rows in the reference (PAY gold, DANGER red, PRESTIGE purple)
levels: [{n, rank, t, stats{id: 0..10}, final?}]
events: [{t, type, …}]
```
| type | fields | what it does |
|---|---|---|
| (level) | n, rank, t, stats | LEVEL card pops at t (0.22 s overshoot), sunburst, holds, the number flies into the badge at t+1.3…1.62 (badge pulses); the rank title rises big in gold at the bottom at t+1.35, holds ~1.75 s, flies to the top-left slot (0.42 s), the old rank fades as it arrives; the level's stats pop in segment by segment after the landing |
| (final level) | final: true | "FINAL LEVEL" with a gold glow over a big warm sunburst (t … t+2.85); badge keeps its number (unless n is numeric); no rank title when a boss starts within 6 s (the boss bar names it) |
| hide | t_end | the persistent HUD is hidden from t to t_end (fade out if t > 0), then slides in |
| item | slot, name, icon | icon pops into the slot with a white flash, slot highlighted ~3.5 s, a name tag above the slot for 1.9 s (not while a rank title or unlock plate is up) |
| quest | id, text, count [from,to] / timer / neither, t_end | card slides in under the stats; count ticks up to t_end (gold number, "/to" white); timer = pie clock filling to t_end; neither = progress bar under the text; leaves at t_end unless done |
| quest_done | id | green ✓ pops, counter/bar turn green, border flashes green; slides out 1.35 s later; the stack closes up |
| toast | name, icon, slot, label?, t_end (default t+3.2) | right-side panel slides in ("NEW ITEM" + name), the item goes into `slot` (or the first free one; `slot: false` = none) |
| stats | values {id: n} | segments pop one by one (0.085 s apart, white flash), green ▲ / red ▼ beside the bar ~3 s; the danger stat reaching max flashes red |
| unlock | text, locked?, icon?, label?, t_end | centre-bottom plate: padlock shakes then opens ("UNLOCKED"); `locked: true` keeps it shut ("LOCKED") |
| boss | name, counter {from, to, unit, t_end}, drain [t0,t1], drain_to, t_end | top-centre name + red bar (fills in), counter plate under it counting (ease-out) to t_end; the bar drains over [t0,t1] with a light trail |
| achievement | text, sub, icon (trophy), label?, t_end | top-centre gold-rimmed popup drops in: medallion + "ACHIEVEMENT" + text + sub, shine sweep (moves down under a boss bar) |
| banner | text, sub, label (default ui.new_area), t_end | top-centre area banner: big Cinzel text between gold rules, small label above, sub below |
| xp | value 0..1 | XP keyframe (eased 0.6 s); a level with xp events uses only them (default: linear from the landing to the next level) |
| danger | stat?, t_end (default t+2.4) | the danger stat's row flashes red (pulsing) |

Icons (flat, outlined, 100-unit paths): sword shield round_shield spear bow axe hammer pickaxe shovel stick staff torch
scroll book quill coin coins bag chest key crown ring gem helmet armor boots horse flag eagle laurel star heart skull
potion map compass anchor wheel gear wrench rifle pistol bomb rocket plane ship tent house castle clock hourglass
warning check lock unlock medal trophy person people dollar briefcase phone laptop flask camera microphone globe food
fire water swords + aliases (gladius, scutum, parma, pilum, aquila, money, danger, prestige…); unknown → gem.

## Measured (2026-10-04, M-series Mac, software 2D, 1920×1080)
- Demo (the example, 56.4 s, dense: a level every ~10 s): 1692 frames, **1574 drawn / 118 skipped**, 64 ms per drawn
  frame → 101 s drawing = **108 s per video minute**; the overlay encode ran 56 s (≈ real time). Signatures: 0.03 s.
- The XP bar (quantised to 1 output px) changes almost every frame when levels are ~10 s apart; in long-form (levels
  ~50 s apart) a synthetic 15-min timeline draws ~43 % of frames → ≈ 50 s per video minute + the encode.
- Output checked: 56.40 s in = 56.40 s out, yuv420p, bt709 primaries/trc/matrix (setparams), audio copied.
- Demo audio (cues only, mixer gains, peak-normalised to −3 dBFS): 107 cues, mean −23.6 dB.

## Design notes
- Colours: panels rgba(28,33,50,.86)→ gradient, 2 px #C9A052 border, soft drop shadow; stat bars #E9B44C / #E0383A /
  #8B6CF0 with a lighter top; gold text = vertical gradient #FFF0B6 → #F5CC5E → #C3861F.
- Fonts: Cinzel 700 (names, LEVEL, titles), Montserrat 800 (labels, quest text), 900 (numbers), 400 (achievement sub).
  Czech/Polish/German glyphs checked by eye (`stills --cz`: ÚROVEŇ, ŘÍMSKÝ VOJÁK, NEBEZPEČÍ, VINNÁ HŮL, ÚSPĚCH…).
- The badge's wreath: two laurel branches (almond leaves, outer + inner row) round the navy disc.
- Sunbursts are kept soft (the 3D shot behind should still read); the final one is warmer and wider.
- Item name tags above the hotbar are skipped while a rank title or unlock plate is on screen (they would collide).

## CLI
```
/usr/bin/python3 quest_hud.py demo [dur [t0]]   # example over the 3D still → /Volumes/T7/frontier-learn/quest_hud_demo/demo.mp4 + sheets
QUEST_HUD_LIGHT=1 nice -n 10 /usr/bin/python3 -u quest_hud.py serve --light   # ONE Chromium serving requests/req_*.json
                                          # (stills / icons / demo / quit) — the HUD script reloads per request
/usr/bin/python3 quest_hud.py stills [--cz] 1.2 7.5 …   # single frames over the still (--cz: Czech glyph check + banner/danger)
/usr/bin/python3 quest_hud.py icons       # icon library sheet
/usr/bin/python3 quest_hud.py sounds      # remake the SFX, print peak/RMS
/usr/bin/python3 quest_hud.py cues        # the example's cue rows
```
Run with nice -n 10; frames belong on the T7 (never /tmp or the scratchpad).
