# gen_dubai — design (autostyle v2.1, learned from a viral reference)

**Title:** How Dubai Built a City Out of the Desert (2:10 narration, 8 beats).
**Reference:** a 38-minute faceless documentary about the Al Maktoum family and Dubai (FINAiUS, Nov 2025, 1.2M views,
about 2x that channel's recent median). It tells this same story. Full analysis:
`~/.frontier-learn/autostyle2/build/v21/dubai/STYLE.md` and `ref/` (contact sheets, step strips).
We copy the technique, not the identity: no logo, channel name, intro sting or wording from it.

## What I learned
That film earns its views with a **physical, warm, literal** edit. Every sentence gets a picture of the thing it
names. Graphics are never flat cards; they are places lit like a set:
- the relief map with dust blowing over it;
- the ruler's portrait in a frame by candlelight;
- the city's real street map, tilted, with glowing photo cards;
- a flag planted in a glowing country outline;
- a globe at night with red routes.

Only two kinds of type are big:
- the film title, in glowing serif capitals;
- the chapter words, in huge slanted heavy sans.

Everything else is small and quiet:
- serif tags on pastel paper;
- a monospace name typed onto a red bar;
- a condensed lower third with a gold rule.

## Scene types and where they go in this film
| type | signature edit (STYLE.md) | this film |
|---|---|---|
| title | S1, glowing serif over a skyline, then dark | "A City Out of the Desert" on "How?" (0:22.5), after the cold open; it needs a ~2 s voice pause there (the reference holds 8 s, then silence) |
| hexpin | S2, hexagon photo on the relief map, leader-line tags | 0:00 "1966. Dubai Creek, on the Trucial Coast": creek still in the hexagon; tags Dubai Creek / Trucial Coast / 1966 |
| namebar | S3, white figure + mono name on a red bar + ping | 0:23.5 "Sheikh Rashid bin Saeed Al Maktoum became ruler in 1958" |
| outline | S9, country lights up and a flag is planted | 0:31 "borrowed ... from Kuwait": KWT + Kuwaiti flag. 1:43 "Abu Dhabi stepped in": AUH in red + Abu Dhabi flag |
| citymap | S7, OSM street map of the Creek with photo cards | 0:33-0:40 "to dredge the Creek, 1959 to 1961": creek stills as cards on the real creek |
| chapter | S6, heavy slanted words | "Built on Sand" (1:10 "Proof: Palm Jumeirah"), "The Bailout" (1:38); max one a minute |
| portrait | S4, framed picture by candlelight | 0:55 "His son, Sheikh Mohammed" (brass plate with his name) |
| globe | S8, night globe with red routes | 0:57 "turned that instinct toward tourism": routes Dubai -> London / Moscow / Mumbai / Beijing / New York / Lagos |
| blocks | S10, extruded 3D number on a table | "94,000,000 m³" (1:16, Palm sand), "828 m" (1:34, Burj Khalifa) |
| lower | S5, condensed lower third with a gold rule | 1:51 "the president who'd just bailed Dubai out": Sheikh Khalifa bin Zayed, President of the UAE |

The director picks from these with the kit.json prompt. Each scene gets its media from the engine:
- `S.photo`: a person's real photo, for namebar, portrait and lower (photo_types);
- `S.frame`: a sharp footage still, for chapter, lower, hexpin and citymap (frame_types).

## How it maps to the engine
- **kit.js** = `data/gulf_data.js` + `src/kit.src.js`. Rebuild with `python3 prep.py` (data) and `python3 build.py`
  (kit). Then `python3 make_manifest.py` writes kit.json.
- **Real data only.** The relief, outlines and city lights are Natural Earth. The streets and water of the Creek are
  OpenStreetMap, fetched once in prep.py (ODbL; credit in the description). Nothing is drawn as decoration.
- **look_overrides.json** carries the rest of the edit:
  - full frame and a natural grade;
  - the cream duotone (`duotone_era`) on archive shots;
  - slow push-ins and one dip to black at the end of the hook;
  - a soft vignette and no captions (the reference has none);
  - terrain maps with a warm-gold satellite grade;
  - the `epic_history` sound vibe;
  - photofx leader callouts and the desk-lamp headline skin;
  - no extra cinema cards, because the kit's own title and chapters do that job.
- **Pacing.** The reference's pacing is: cut 5 s, a graphic every ~45 s, graphics + built scenes ~27 % of the body,
  a 1.2 s crisis montage. It is written in look_overrides.json as `pacing`. The engine drops that key today (it is a
  style key, not a look key), which is an open issue for the wire workstream.

## Not rebuilt, and why
- **The rotoscoped white-silhouette tableaux** (diners at a feast, one figure in red). They need segmentation of real
  footage per shot. namebar gets close to the look by blowing a portrait out to a glowing white figure.
- **The 3D city flyover** in the hook. It needs building heights; satzoom has OSM buildings and could do it later.
- **The silence after the title.** The kit cannot mute the music bed. The mix should duck to zero for about 1.5 s
  after the title scene ends.
