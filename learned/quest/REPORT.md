# QUEST: style bible (learned 2026-10-04)

**Source:** Robin's reference `~/Downloads/avatar/cEjB3yMAoeyqBZCu.mp4`, 56.4 s, 1280×720 30 fps, "Every level of the
Roman army" (Tiro → Legionary → Optio → Centurion → Primus Pilus → Legate). Copy + frames + transcript on the T7:
`/Volumes/T7/frontier-learn/vgame_ref/` (ref.mp4, transcript.json with word times, frames/, sheets/).

## 1. The style in 10 lines
1. History told as a **video game you play**: "Level 1. You're a tiro…" — the viewer is the hero and levels up.
2. **Chibi toy characters WITH faces**: a big round head (~45 % of the height), dot eyes with a white catch-light,
   short brows, pink blush, a button nose; tiny body, mitten hands, stubby legs; matte plastic/clay, soft shading.
3. **Low-poly bright world**: faceted rolling hills, saturated grass green, cypress cones, umbrella pines with flat
   faceted canopies, white puffy clouds, pale stone roads and columns, cream tents. Soft sun shadows, no grain.
4. **A permanent game HUD** over every shot: level badge + rank + XP bar (top-left), 3 stat bars (top-right),
   quest cards under the stats, a 6-slot item hotbar (bottom-centre).
5. **Level-up card** at every level: gold "L E V E L" + a huge white number + rotating gold sunburst, the 3D shot
   pulls focus behind it while the hero's outfit changes; the card flies into the badge; the rank name appears big
   in gold serif under the hero, then flies to the top-left.
6. Each level shows **one concrete fact as a game mechanic**: a quest with a counter (MARCH 20 ROMAN MILES 17/20,
   IN 5 HOURS ⏱), a build quest that completes (BUILD A FORTIFIED CAMP ✓), a stat jump (DANGER fills), an item
   pickup toast (VINE STICK), an unlock (🔒 UPPER CLASS), a boss bar (LEGATE + 4,043 SOLDIERS counting).
7. **World-space game tags**: NPC name plates (OPTIO, CENTURION), "YOU ▼" over the hero in a crowd, a red ⚠ + bar
   over the one in danger, an RTS green selection box round a unit.
8. **Scale shots**: one hero → a squad → a century grid (80) → a legion of thousands, instanced, top-down/wide.
9. **Fast edit**: 22 cuts in 56 s (median ≈ 2.4 s), every cut on the words; smooth game-camera moves (follow,
   orbit, push-in, crane down, top-down), never static.
10. **Twist ending**: "Final level" behind a golden gate — then the level map pulls back: the top rank was never
   reachable from level 1 (LEVEL 1 crossed out in red). Bookended by the level map at 0 s.

## 2. Measured
| | |
|---|---|
| Length | 56.4 s, 150 words, 160 wpm, no captions |
| Cuts | 0.77 4.13 8.13 9.97 11.83 13.67 19.77 24.27 26.6 28.1 33.33 35.73 38.37 40.73 45.03 46.63 47.2 50.47 51.53 53.1 54.43 55.63 |
| Levels | L1 0.0 · L2 10.1 · L3 19.8 · L4 26.7 · L5 35.8 · FINAL 45.1 → ~9–10 s per level |
| Level-up | card pops (0.2 s, overshoot) → holds 1.0–1.2 s → shrinks into the badge (0.3 s); rank title in at the card's end, holds ~1.6 s, flies to the top-left (0.4 s) |

## 3. HUD (1080p px = reference ×1.5)
- **Badge:** gold laurel wreath round a navy disc (r ≈ 54), thin gold ring, "LEVEL" 13 px gold caps on top inside, the
  number white Montserrat Black ~60 px. Centre (117, 117).
- **Rank:** Cinzel Bold white caps, cap ≈ 30 px, x 219, baseline ≈ 99, soft dark shadow. Under it "XP" 11 px gold
  + a bar x 250–590, y 135–147, navy track, gold fill that grows through the level.
- **Stats panel:** x 1449–1878, y 36–189, radius 9, navy rgba(28,33,50,.86), gold 2 px border (#C9A052). 3 rows
  (PAY / DANGER / PRESTIGE): icon, Montserrat ExtraBold 16 px caps tracked +1.5, a 10-segment bar on the right
  (14×17 px segments, gap 4): gold #E9B44C, red #E0383A, purple #8B6CF0; empty #141925. A new segment pops white
  first; a rising stat gets a green ▲ beside it.
- **Quest cards:** same width, 60 px tall, 12 px gaps under the stats: text Montserrat ExtraBold 18 px caps; a
  counter right (current gold, "/20" white); a timer card with a pie clock; done = green ✓. Slide in from the right.
- **Hotbar:** 6 slots 75×75, centred, y 963–1038, pitch 88, navy-slate translucent, gold border; flat item icons;
  a new item pops in with a white flash; the selected slot gets a bright border.
- **Toast (item):** right side, 426×100 px panel, item icon + Cinzel caps 33 px gold-white; slides in from the right,
  holds ~3 s.
- **Unlock:** centre-bottom plate 556×147, 🔒 + Cinzel caps 45 px.
- **Boss bar:** top-centre name (Cinzel caps 39 px tracked +0.3 em), red bar 576×26 with dark rim and gold edge,
  a counter plate under it ("4,043 SOLDIERS") that counts up.
- **Final level:** "FINAL LEVEL" Cinzel white caps ~60 px with a gold glow over a sunburst.

## 4. Sound (by ear from the mix)
Narrator: calm, bright male, 160 wpm, short sentences. Light adventure-orchestral bed; a sparkle/chime on every
level-up, whooshes on card moves, coin ticks on counters, a thump on the boss bar.

## 5. Script skeleton
"Level N. <Rank>[, <what it is in 6 words>]." → one or two concrete, filmable facts (a number, a duty, a danger) →
next level. Last level: "And the final level. <Rank>. <what it commands>." → "But here's the catch." → the twist in
two short sentences. No intro, no "in this video". Numbers in words for the voice.

## 6. QUEST does better (Frontier version)
- Works for **any** progression title (ranks, careers, eras, an animal's life, a city's growth): the director turns
  the title into levels, stats, quests, items and unlocks.
- Long-form: 10–20 min = 10–25 levels, each a mini-chapter with 3–6 shots and 1–3 game events.
- Game devices beyond the reference: RTS selection box with a unit count, damage numbers, minimap of the level path,
  achievement popup, "NEW AREA" place banners, a boss health bar that drains, a save-point between chapters.
