# XEDIT template library (`xedit/library/`)

Frontier 6 never writes code per video. A **template** is a finished, tested composition with typed **slots**; a cheap model
only picks a template id and fills the slots as JSON, `expand.py` validates them and writes an XCOMP spec, `xcomp` renders it.

```
library/
  expand.py        template + slots + brand → XCOMP spec · previews · self-test · catalog   (generic: every family uses it)
  _families.json   per family: default BRAND, default packs; pack_deps / pack_order; shared option definitions
  <family>.json    a LIST of templates (cobra.json 25, ember.json 15, showcase.json 20, roster.json 11, gambit.json 31, intel.json 30, pages.json 15 (real page captures — pagecap.py + pages_prep.py), blueprint.json 21 (blueprint + relief map, skills_quad.js), dossier.json 17, gallery.json 13, meta.json 15, casefile.json 6, faces.json 5, heads.json 1 + heads2.json 2, … a new family = a new file + a _families.json entry)
  combos.json      multi-beat COMBO templates (`parts`) of the families above, extras.json single templates for pack devices no family used yet
  _meta.json       looks / needs / cost_ms_per_frame of EVERY template (written by _src/tags.py, merged by load() where a template leaves the field empty)
  PLAYBOOK.md      beat → ranked templates per look group, durations, transitions, sound grammar, creativity + speed rules (playbook.json = the director's copy)
  ENGINE_FEEDBACK.md  template defects the engine found in real renders (engine writes, library fixes and marks them)
  _src/            the generator scripts that write the JSON (python3 library/_src/cobra.py; common.py = person_params / opt / write helpers) — the editing point:
                   change the .py, re-run it, `previews <ids>`. A second builder can write its JSON by hand instead: the JSON is the truth
  _harness.js      the browser-less smoke test behind `expand.py dry` (node + a fake DOM)
  assets/          the example kit the templates' `example` slots point at (people / places / cards / docs / props, CREDITS.md)
  examples/<id>.json   the example spec of every template (paths relative to the file) — `expand.py spec ID OUT.json`
  previews/<id>.jpg    3-frame preview strip of every template (+ _report.json: ms per frame, page warnings)
  LOG_<family>.md  decisions, what is weak, what was dropped
```

## Run (from `~/Desktop/Frontier`)
```
python3 -m xedit.library.expand list [family]                 ids, durations, titles, slots
python3 -m xedit.library.expand catalog [family] [--json]     what the director reads (id | use_when | dur | slots | options)
python3 -m xedit.library.expand spec ID [OUT.json]            the example spec
python3 -m xedit.library.expand selftest [family|ID …] [--render]   structure check (+ a real preview render)
python3 -m xedit.library.expand dry [family|ID …]             browser-less smoke test: node + a fake DOM expand and draw 3 frames (no Chromium, ~0.3 s each)
python3 -m xedit.library.expand preview ID [t t t]            3-frame strip → previews/<id>.jpg
python3 -m xedit.library.expand previews [family|ID …]        many; ONE browser (see "one Chromium")
python3 -m xedit.library.expand serve   /   stop              a long-lived browser that answers preview requests
python3 -m xedit.library.expand sheet [family]                one contact sheet of the previews (previews/_sheet_<family>.jpg)
python3 -m xedit.library.expand examples                      rewrite examples/<id>.json for every template
```
From Python:
```python
from xedit.library import expand as lib
lib.catalog("cobra")                                   # director-facing text (or catalog("cobra", as_json=True))
lib.check_slots("cobra.name_cascade", slots)           # [problems] — the director repairs ONCE, then code drops the template
lib.dryrun(spec)                                       # {err, warn, layers, sfx, frames} without a browser
spec = lib.expand("cobra.name_cascade", slots, brand=None, dur=3.0, options={"side": "right"})
from xedit import xcomp; xcomp.render(spec, "out.mp4")   # (full renders only through the machine lock, see xedit/README.md)
spec = lib.compose([{"template": "cobra.name_cascade", "slots": {...}, "dur": 3.0}, {"template": "cobra.date_stamp", "slots": {...}}], brand)
```
`expand()` returns a plain spec dict: `duration, packs, images {id: {src, person, max, fade}}, timeline [...], layers [...], post,
camera, dof, background, lib_fonts` + underscore keys (`_template _slots _options _brand _problems _sfx _dur`) that xcomp ignores.
`strict=True` (default) raises `SlotError` listing every bad slot; `strict=False` returns the spec with `_problems`.
Debugging a preview job (`expand.request([job])` / the `serve` queue): besides `id times slots options brand dur out`, a job may carry `"spec": {…}` (render this
spec instead of the template's expansion — patch an expanded spec in Python and look at it), `"eval": "<js expression>"` (evaluated in the page after build:
`XC.ids()`, `XC.inspect(id)`, `XC.camAt(t, {})` → `report.eval`) and `"full": "<dir>"` (also write every frame at 1920x1080 as <id>_<t>.jpg).

## A template
```json
{"id": "cobra.name_cascade", "family": "cobra", "title": "Name beside the person",
 "use_when": "one sentence the director reads: the narrative beat",
 "slots":   {"person": {"type": "cutout_person", "required": true},
             "name_lines": {"type": "text_lines", "required": true, "min": 2, "max": 3, "max_chars": 13}},
 "options": {"side": {"use": "side"}, "grade": {"use": "grade", "default": "teal_past"}},
 "dur": [2.2, 3.6], "dur_default": 2.8,
 "brand": ["display_font", "accent"],
 "expand": {"skills": [ {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {"plate": "{slot:place}"}},
                        {"skill": "stack_name_cascade", "t": 0.4, "params": {"lines": "{slot:name_lines}", "font": "{brand:display_font}"}} ],
            "layers": [ ...raw XCOMP layers, same references... ]},
 "spec": {"post": {"vignette": 0.35}},    "fonts": ["Caveat"],    "packs": ["r06"],
 "sfx": [{"t": 0.2, "sound": "whoosh", "db": -14}],
 "example": {"person": "assets/people/oswald_usmc.png", ...},  "example_options": {"side": "right"},  "preview_t": [0.6, 1.3, 2.6],
 "notes": "what makes it look right (from the study)"}
```
Pure data: no JS per template. The nodes are `{skill, t, dur, params}` of the XCOMP skills (`xedit/registry.json` lists every skill
and its params). Node keys: `skill`, `id`, `t` (relative to the instance start), `dur`, `params`, `when` (`"slot"`, `"!slot"`, or `"=expr"`),
`for_each` (a list slot: the node repeats for every item with `{item}`, `{i}`, `{n}`), `when_each` (`"=expr"` per item).

### Slot types (keep them this small and consistent — the director and `assets.py` rely on it)
| type | value the director gives | asset kind (`assets.py`) | notes |
|---|---|---|---|
| `cutout_person` | path to an RGBA cut-out of ONE real person | `person` | face box (YuNet) + framing fields are derived (see below); `tone`, `crop`, `fade` attributes |
| `cutout_object` | path to an RGBA cut-out of an object / occluder | `prop` | auto-cropped to its opaque bbox (`"crop": "none"` keeps the registration: foreground strips) |
| `photo` | path to a real photograph used whole (a card) | `photo` | |
| `place_photo` | path to a landscape backplate | `place` | real photo or painted set, ≥ 1280 px wide |
| `document` | path to a scan of a real document | `doc` | never a generated record |
| `footage` | path to a clip (mp4/webm) or a still | `footage` | XCOMP shows the POSTER frame (core video layers are not drawn yet, see CORE_REQUESTS) |
| `text` | one short string | – | `max_chars` |
| `text_lines` | list of lines (a string is split into words / lines) | – | `min`, `max`, `max_chars` |
| `date` | the date as it should read | – | `.year` modifier |
| `number` | `5`, `"1.1M views"` or `{value, unit, label, prefix, suffix}` | – | `.text .value .unit .label` |
| `place_name` | `"Huelva, Spain"` or `{name, lat, lon}` | – | `.name .short` |
| `quote` | `"text"` or `{text, by, date, key: [words]}` | – | `.lines .by .date .key .attribution` |

Slot attributes: `required`, `doc`, `multiple` + `min`/`max` (a list of pictures), `max_chars`, `default`, `fade {left,right,top,bottom}` (soft edges),
`tone: "ember"` (amber gradient map copy — the family finishing `assets.py` also applies), `crop: "tight"|"none"`.
GAMBIT / INTEL prints (baked by `expand.py`, cached in `build/`): `tone: "gambit"` (grayscale offset print, brand-blue shadows; `print_h` / `print_w` size the bake), `crop: "head"` (a head-and-shoulders token cut from a cut-out) · `"circle"` (a torn-edge round portrait) · `"window"` (a 16:9 torn window cut round the focus; `window_aspect`), `face_crop: {aspect, h, dy}` (any `photo` / `place_photo`: the library cuts `aspect` round the face — YuNet — `h` = crop height in face heights, `dy` shifts it down; falls back to a centre crop), `tone: "mono"` / `"red_duo"` (grayscale / red-tinted print of the crop), `kit: true` (a slot the library fills itself from its `default` path — props whose image id the pack hard-codes, `pawn` `pieces_left` `tv` `mic` …; hidden from the catalog).
Pictures may be a path (relative to the library folder, `~` ok) or `{src, max, fade}`.

**Derived fields** the templates can reference (`{slot:person.h_frac}` …): cut-outs get `kind` (bust | half | full), `h_frac` (0.80 / 0.84 / 0.88: the
figure height in frames), `bottom` (1.03), `aspect`, `face_h`, `face_y`, `face_u/v/ww/hh` (head centre + size inside the figure); every picture gets `aspect`.
Expression helpers know where the head lands: `face_px('person', x)`, `face_world('person', x)` (world px relative to the centre), `face_r('person')`.

### Options
Style choices that need no asset: `"grade": {"values": [...], "default": ...}` or `{"type": "number", "min", "max", "default"}`; `{"use": "grade"}` takes
the definition from `_families.json → shared_options` (grade, side, particles, grade_showcase). Reference: `{opt:grade}` / `opt_grade` in expressions.
The director passes `options={...}` next to the slots.

### References and expressions inside `params` / `spec` / `layers`
`{slot:NAME}` (whole value; a picture = its image id) · `{slot:NAME.field}` (`.0 .first .last .n .joined .upper .lower .title`, person / number / quote / place fields; `.n` of a string = its length; `{slot:NAME.@i}` = the i-th item of a list slot inside `for_each` / `$map` / `$range`)
· `{brand:KEY}` with colour filters `{brand:accent|lighten:0.3|darken:0.2|alpha:0.5|mix:#hex:0.4}` · `{opt:NAME}` · `{id:NODE}` (the prefixed id of another node)
· `{dur} {t0} {i} {n} {item} {item.field}` · `"=expr"` numbers: `"=dur*0.4"`, `"=min(0.075, 1.3/maxlen_quote)"`, `"=0.3 if opt_side=='left' else 0.7"`,
tables `"=[[0.3,0.4],[0.6,0.2]][i]"` (names: `dur t0 i n len_<slot> maxlen_<slot> maxline_<quote slot> nw_<slot> val_<slot> opt_<name>`; functions `min max abs round floor ceil clamp sqrt len int float`).
`maxlen_<slot>` = the longest line of a text_lines slot / the characters of a text; `maxline_<slot>` = the longest of a quote's balanced lines (`quote.lines`).
A reference to an optional slot that was not given DROPS the param (the skill default applies — use `{"$if": "slot", "then": X, "else": null}` when the
default would invent something, e.g. a placeholder subject). Helpers: `{"$map": "slot", "each": {...}}`, `{"$range": "=N", "each": {...}}`, `{"$cat": [A, B]}`, `{"$lower": X}`, `{"$if": ..}`.
Times inside params are ABSOLUTE (`"=t0+1.2"`); node `t` is relative (`t0` is added). Raw `layers` use the same references and absolute times.

## Brand (one video = one identity)
Six tokens: `display_font text_font ink accent accent2 ground`. A template declares the ones it reads (`brand`), the DEFAULT brand of a family lives in
`_families.json`, a video passes its own (`expand(..., brand={...})`) and every template re-skins. `ground` is always applied as the spec background. Fonts outside
`kit.json` are embedded by `expand.py` (`lib_fonts`, registered by `js/skills_lib.js`). Known pack limits (colour/font hard-coded inside a skill, see CORE_REQUESTS):
EMBER captions are InterVar, `doc_strips_float` strips are EB Garamond, the neon strokes are yellow, `sc_type_tag` / `sc_note_slap` are Courier Prime.
GAMBIT: the ring / calendar procedural generators (`gb_ring`, `gb_calendar`) draw their colours themselves (the library paints them from the brand only where a param exists); INTEL: the wallpaper type, the neon label faces and the neon colours of `context_pullback_board` are pack-fixed (Courier Prime / Caveat / yellow) — `neon_loop_label` takes `core` / `glow` and the library passes the brand ones.

## Packs
`expand.py` finds which `js/skills_<pack>.js` defines each skill, adds `pack_deps` (showcase needs ember), orders them (`r06 … ember lib showcase`) and writes
`spec.packs`; `xcomp` then bundles only those files (a wrapper adapter names the skill it wraps in `params.base` — or `params.wrap` when the wrapped skill has a `base` param of its own: that skill's pack is added too).
`js/skills_lib.js` (+ `js/skills_libgi.js` for GAMBIT / INTEL, ordered after it: `… ember roster pages lib libgi showcase`) = the library's own adapters — new ones only when a slot cannot be expressed with existing skills or a pack skill breaks a library rule:
| adapter | wraps | why |
|---|---|---|
| (fonts) | `S.lib_fonts` | registers the brand fonts that `kit.json` does not ship (Caveat, a client's display face) before build |
| `lib_photo_cascade` | `sc_photo_cascade` | plain photographs get a paper border (the skill expects pre-baked torn cards) |
| `lib_ink_card` | `portrait_ink_title_card`, `ember_number_card`, `ember_quote_card`, `sc_ink_portrait` | the black ink is drawn SEE-THROUGH (`ink_op`) and the scene it bursts over stays alive (`keep`): the words never sit on a flat black ground |
| `lib_caption` | `ember_caption` | draws the caption above an ink-transition group (`depth: 'screen'`) |
| `lib_yt_card` | `yt_card_rise` | a translucent plate behind the title / view row so the real video title reads on the busy icon wall |
| `lib_doc_strips` | `doc_strips_float` | the readable strips keep to two side columns (the face stays free), near defocused ones sweep along the top / bottom edge |
| `lib_gb` (+ `lib_gb_layers` `lib_gb_fx` `lib_gb_memo`) | every `gb_*` / `redaction_memo` skill of skills_gambit.js | re-skins the poster to the brand (Klein blue / red / grey / Anton / typewriter) — colours, faces and shadows are hard-coded in the pack; `wrap` names the skill, `brand` the tokens |
| `lib_ix` | the intel_a / intel_c skills with pack-fixed faces | maps the pack's faces (Courier Prime, Lora, Inter, EB Garamond, the dossier fills) onto the brand faces; one-level nested param merge |
| `lib_end` | (instance close) | closes every layer still alive at the instance end — most intel_a skills have no `end` param |

## Looks, cost, needs (library builder 4, 2026-10-16)
Every template carries three fields the director uses to keep ONE identity and to stay fast (template value first, else `_meta.json`):

| field | meaning |
|---|---|
| `looks` | the look groups it belongs to — a video picks ONE group and varies the devices inside it (the brand re-skins every template) |
| `needs` | `{cutout, plate, page, footage, usd}` its REQUIRED slots cost before rendering: WaveSpeed cut-out $0.004 · AI plate $0.03 (only when no real photo exists) · a pagecap capture · a footage clip |
| `cost_ms_per_frame` | draw ms per frame in the preview browser × expected draws (1.0 stepped / shutter-1 looks, 1.8 smooth = the fast shutter's measured mean); `cost` keeps `{draw_ms, max_ms, draws, stamp}`. The draw only — an engine render adds capture / JPEG / pixel check per frame; use it to RANK templates, not as a wall-clock promise |

Look groups: **dark-archival** (real archival photos / documents on dark boards and desks, red as the only hot colour — INTEL, DOSSIER, CASEFILE, ROSTER) ·
**diorama** (real cut-outs in a 2.5D world, grade + light carry the mood — COBRA, FACES) · **painted** (painted / AI sets, candle-light, ink, occluders, serif
titles — EMBER, SHOWCASE, GALLERY) · **paper-collage** (screen-printed paper, torn windows, stamps, strings, 12-15 poses/s — GAMBIT, HEADS, CASEFILE) ·
**flat-graphic** (flat-vector heroes, maps and numbers on one colour field — BLUEPRINT) · **page** (real web / newspaper pages filmed as objects — PAGES) ·
**screen-digital** (screens, phones, UI cards, LED glitches, neon numbers — META, the YouTube cards). Refresh: `previews` of the changed families, then
`python3 xedit/library/_src/tags.py` (it also prints the median and the slowest cost).

## Combos (`parts`)
A combo template has `parts` instead of `expand`: `[{"template": id, "slots": {part_slot: combo_slot | "combo_slot.N" | {"value": X}}, "options": {...},
"share": 1.0, "cut": true, "seam": {"skill", "dur", "lead", "params"}}]`. Its duration range is the sum of the parts' ranges (`combo_range`), each part gets a
share of the duration inside its own range, the combo's brand runs through every part, and every seam gets `lib2_part_cut` (ends the old layers, resets the
camera to the identity on that frame) — plus the optional `seam` transition skill (GAMBIT `tear_away` at the cut, `smear_exit_cut` / `blur_out_cut` with `lead`
seconds before it). The combo's slots are the union of what the parts map (same name = the same picture in every part). Generators: `_src/combos.py` (older
families), each new family's own file (dossier / gallery / meta / casefile x_* templates).

## Slot features added by builder 4
`variants` (a tone / gradient-map copy of the same picture → `{slot:NAME.<variant>}` is its image id; brand colours allowed in the stops) · `face: true`
(YuNet face box of the final picture → `{slot:NAME.fu fv fw fh has_face}`) · `focus_box: "<pagecap box>"` (PAGES: capture size + that box →
`{slot:NAME.pw ph fx fy fbw fbh}`, for cameras that must keep the frame covered by the page) · cut-out edge guard (a cut-out whose alpha reaches its photo's
own border gets a soft fade on those sides — never a chopped edge; `guard_edges: false` / `fade` / kit / `crop: none` skip it).

`js/skills_lib2.js` (ordered with the lib adapters): `lib2_part_cut` (combo seam) · `lib2_cam` (camera keys relative to the node + a creep, a hold never stops) ·
`lib2_layer` (one raw layer per list item, `for_each`-friendly) · `lib2_focus` (defocus in / out of the whole frame WITHOUT black — the library's dip) ·
`lib2_edge_soft` (the frame's outer edges defocused + darker like a macro lens: words a close-up cuts at the edge read as depth, not as a broken crop).
Rules the new templates keep: motion to the last frame, no fade from / to black, no text on a plain colour, no chopped picture edge, stepped motion at 15 poses/s
(never 12 — a divisor of 30 fps), real photographs for real people (AI only for neutral plates and props), in-place changes (typing, counting) blur-free.

## One Chromium
Every preview goes through `xcomp` (the machine-wide browser gate in `motion._PW_START`: waits for memory/swap room; waiters queue behind each other, up to 30 min each).
`previews` / `serve` keep ONE browser for many templates; `serve` stays alive and answers `request()`s dropped in `build/queue/` — start it once
(`nohup python3 -m xedit.library.expand serve &`), then every `preview` / `previews` call is delegated to it; `expand.py` is re-imported before every job, so edits of
the library code (and of the `_src` JSON) take effect without a new browser. Stop it with `python3 -m xedit.library.expand stop` (never `pkill -f`: it matches your own shell).
`dry` needs no browser at all (node + a fake DOM): it catches skill exceptions, text leaving the frame, persons cut at the sides and thin sound-cue gaps in ~0.3 s per template.

## Adding a family or a template
1. `_families.json`: add the family (title, default `brand`, `packs`). 2. `library/<family>.json`: a list of templates (write it by hand or with a `_src/<family>.py`).
3. `selftest` (structure), `dry`, 4. `previews`, LOOK at every strip: no empty areas, no text on a black / empty ground, no cut-off people, no text overflow, one font family per
role. 5. Fix or drop. Rules the director enforces: a composition ≤ 4.5 s unless it carries ≥ 3 events, an event every ≤ 1.2 s, no static frame > 1.5 s, people fill ≥ 45 % of
their window, text always on a picture.
