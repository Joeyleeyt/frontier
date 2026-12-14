# gen_msft — BRAND GLOW (learned) — design notes

**Title:** How Microsoft Swallowed a $4 Billion AI Startup (2:54 script, 8 beats, 2019-2025, Redmond / San Francisco).
**Learned from:** MagnatesMedia, "The INSANE Truth About OpenAI" (1.23M views, 2025-08, same story world). Full
analysis: `~/.frontier-learn/autostyle2/build/v21/ms/STYLE.md`; reference sheets in `v21/ms/ref/sheets/`.
Technique only: no channel name, logo, intro sting, watermark or its own branding is used.

## What the reference does (and why it goes viral in this niche)
1. One glow colour taken from the subject's brand over near-black (mint for OpenAI). Every graphic of the film
   shares it, so 40 minutes read as one designed object.
2. Literal to the word: the person, the brand, the year, the emotion appear on their word. On-screen text is a
   keyword (1-3 words), a name, a number or a real quote, never the sentence.
3. People are black-and-white photographs in the dark, their company's mark over their chest.
4. Back-lit silhouettes from behind stage "people facing a power" (an audience, three people at monitors).
5. Chapters are PART cards (metallic heavy caps, a HUD, black before and after); the first is introduced by an AI
   chat bar typing its question.
6. The camera never stops (41-52 % of frames move): pushes, drifts, dives into photo prints.
7. Sound: silence, riser, impact on each chapter and year card; UI typing; whooshes on dives.

## How it maps to THIS film
- **The glow is Azure blue** (#3DB4FF, white core #EAF6FF): the film is about the swallower, so Microsoft owns the
  light. OpenAI keeps a cold mint (#91FFCD) in the palette for its own moments. Red (#E10505) = one word at a time
  ("exclusive", "fired"). Highlighter #F5FF23 = the phrase that matters in a quote.
- **The emblem is the Microsoft four-pane mark**, drawn by the kit (metallic in title / chapter cards, real colours on
  a person's chest and on the brand scene, neon on the swap). OpenAI's knot is never drawn: its name is set in type.
- **Prompt bar = Bing Chat's own story.** The film's turn is a chatbot launch, so the first chapter opens on an AI
  chat bar typing "Who really controls OpenAI?" and answering with the chapter name.
- **Literal mapping of the script** (what the director should put where):
  | script beat | scene |
  |---|---|
  | "His name: Satya Nadella" | `tracker` Nadella, CEO of Microsoft since 2014, mark microsoft |
  | "A post from the CEO" (Nov 20, 2023) | `quote` the real post, highlighter on "will be joining Microsoft" |
  | after the contradiction (~0:20) | `title` HOW MICROSOFT SWALLOWED / a $4 billion AI startup |
  | "July twenty-second, twenty nineteen" | `date` 2019 / July 22 / red "exclusive" + Altman's face |
  | "exclusive cloud provider" | `brand` Microsoft, kicker AZURE, labels, meter 100 % "OpenAI's compute" |
  | "ten thousand graphics processors ... five most powerful" | `crowd` "TOP 5" with GPU icons |
  | "reported at ten billion" | `number` $10,000,000,000 |
  | "Bing Chat ... GitHub Copilot ... Microsoft 365 Copilot" | `network` OpenAI -> the products |
  | "the board fires Altman" | `crowd` FIRED, locks, red smoke |
  | "non-voting observer seat" | `swap` NO SEAT -> OBSERVER |
  | "around twenty-seven percent ... one hundred thirty-five billion" | `number` 27% / $135,000,000,000 |
  | "The exclusive Azure arrangement ends" | `swap` EXCLUSIVE -> ENDED |
  | Nadella on stage (Feb 2023 Bing event, if the footage has it) | `print` with a handwritten name |
- **Chapters** (3-minute film): Part 1 The Quiet Terms (prompt), Part 2 The Compute, Part 3 The Weekend (chapter).

## The 12 scene types (kit.js)
title, chapter, prompt (signature), tracker (signature: B&W person + mark + yellow keyword + shoulder silhouette),
date (signature: year + face + red word), crowd (signature: back-lit audience + giant word + icons + red smoke),
brand (signature: desks + mark + kicker + labels + pie), print (signature: print on a desk, camera dives in,
handwritten names with arrows), quote (signature: line -> bright box -> card, highlighter), number (chrome count over
a blue backlight with out-of-focus banknotes), network (node on a blue city map, lines to pins), swap (neon word
change over a dark B&W picture).
Engine wiring (kit.json): `photo_types` tracker/date/swap/quote get the person's real photo when the director gives
`subject`; `frame_types` print gets a sharp still; `grounds` per type; `sounds` per type on the measured beats.
People photos are keyed in the page (flood fill from a flat studio border) or fall back to a soft oval vignette;
a real cutout (`S.cut`) is used when the engine provides one.

## The rest of the edit (look_overrides.json + pacing.json)
Full 16:9 frame, teal_steel grade, alternate pushes, B&W freeze-punch on named people, dip to black at chapters,
glitch at the end of the hook, flash on reveals, highlighter hero / focus-pull labels, bloom glow, no captions
(the reference has none), chapter and year cards left to the kit, photofx float entrance + fade ground + glow line.
pacing.json (not applied by the engine yet): cut 3.1 s, a graphic every ~18 s, scene share body 0.5 / hook 0.6.

## Deliberate departures from the reference (Robin's documentary rules)
No AI-generated people or scenes (the reference uses many): silhouettes are drawn shapes, every face is a real
photograph, footage keeps half the screen. No banknote rain as the main image (the bills are small and out of
focus). Captions off as measured; if Robin wants them back, `captions.mode` = `line` at the bottom.
