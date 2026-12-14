# README_final — small utility devices (builder: final, 2026-10-10)

Three additive devices written while fixing the 36 s sample. Each one is a beat `{ "t": <s>, "device": "<id>", ... }`.
They draw nothing of their own; they fix hand-overs between other devices. Deterministic, pure in t.

## fill_hold — keep a region fill on top for a short window (fill hand-overs without a gap)
Region fills are one table column per region, and the LAST writer of a frame wins. A new `fill_flash_tint` on a region that
already has a fill starts with 2 frames of "glass" white at alpha .3 -> .92, which REPLACES the old fill: the bare map shows
through for 2 frames (sample 1.47-1.50 yellow -> dull green -> white). `fill_hold` writes the old fill in `late()` (after every
device's update), so it wins until the new flash is opaque, then lets go.
| field | default | meaning |
|---|---|---|
| `target` | — | region key / a3 / group, or a list |
| `role` / `color` | — | the fill colour to keep (same as the old beat's) |
| `alpha` | 0.85 | fill alpha to keep |
| `until` | t | end of the hold; for a flash hand-over use the flash `t + 0.067` (its f2) |
| `out` | 0 | linear fade after `until` (s) |
| `glow` | 0 | 0 = also clears the region's glow/bloom inside the window (the new flash's bloom would otherwise show over the old fill); `null` = leave the glow alone |
| `outline` | null | `'#ffffff'` keeps a white outline (alpha .95, `outline_px` 2.5) - the new flash ramps its outline in from 0 |
Silent. Example (sample 1.48):
```json
{"t": 1.48, "device": "fill_flash_tint", "target": "KOR", "role": "a", "until": 6.0, "out": 0.05, "sfx": "DING", "db": -8}
{"t": 1.48, "device": "fill_hold", "target": "KOR", "role": "a", "alpha": 0.85, "until": 1.547, "outline": "#ffffff"}
```
Same for a group fill under a member flash (1945: KOREA gold, then N38 flashes at 18.50):
`{"t": 18.5, "device": "fill_hold", "target": "N38", "color": "#e2ad35", "alpha": 0.88, "until": 18.567}`.
(For a FLOOD over an old fill use `fill_flood_point`'s own `under: {color, alpha}` instead.)

## sfx_cue — sound cues straight from the timeline
For moments whose device logs no cue (or the wrong time): a ledger page turn, a DING when a written date lands, a THUD per
red X of `ghost_family` items (it logs the X THUD only for a top-level `x`), an AIR that must swell INTO a pop.
| field | default | meaning |
|---|---|---|
| `name` + `db` | —, -10 | one cue at the beat's `t` |
| `cues` | — | `[{t, name, db}]`, absolute times (instead of `name`) |
Names = the kit: ding shimmer whoosh air thud pop ticks comedy riser chime pencil paper stamp rip. Same convention as every
device: LEAD sounds (whoosh / air / riser) are logged at their START (the mixer adds the kit anchor: air peaks +0.53/+0.63 s,
whoosh +0.13..+0.28 s); hits on the visual frame (the mixer adds +0.06 s). Example (sample, ledger + ghosts):
```json
{"t": 11.6, "device": "sfx_cue", "cues": [{"t": 11.62, "name": "paper", "db": -14}, {"t": 12.45, "name": "ding", "db": -10}]}
{"t": 28.15, "device": "sfx_cue", "cues": [{"t": 27.375, "name": "air", "db": -16}, {"t": 28.25, "name": "thud", "db": -16}, {"t": 28.45, "name": "thud", "db": -16}]}
```
(The mixer picks the kit variant; sample/terra mix: the ledger `paper` cue is set to variant 2 = book page turn.)

## anchor_pin — an invisible map pin other chars devices can ride (and a hard cut)
Registers `id` in lib/sticker.js `REG`, so `char_flag`, `sticker`, rings, sparkles can use `"at": {"id": "<pin>", "dx", "dy"}`.
The pin reports `ok:false` outside [`from_t`, `until`) -> every rider vanishes on that exact frame. Use it for the
flash-wash rule (DEVICE_LIBRARY #14: the historic overlay is cleared ON the flash frame); `char_flag` itself only has a
4-frame fade at its `exit`.
| field | default | meaning |
|---|---|---|
| `id` | — (required) | the REG id riders use |
| `at` | — | `{lon, lat, h?}` or `[lon, lat]` |
| `until` | none | riders disappear from this time on (hard cut) |
| `from_t` | none | riders hidden before this time |
Silent. Example (sample 27.64-30.24):
```json
{"t": 27.0, "device": "anchor_pin", "id": "pin_s", "at": {"lon": 129.05, "lat": 36.55}, "until": 30.24}
{"t": 27.64, "device": "char_flag", "id": "south", "iso2": "kr", "at": {"id": "pin_s"}, "size": 140, "exit": 31.24}
```
Stickers and `ghost_family` have their own hard cut: `"exit": 30.24, "out": "cut"`.
