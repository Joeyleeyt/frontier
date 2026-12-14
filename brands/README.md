# Brand profiles

A brand profile is a channel's defaults: its style, voice, presenter, product and how the script talks. Pick one in
the composer of Frontier Studio (the **Brand** pill) and everything is set; manage them on **Brand Profiles**.

Each profile is one file here, `brands/<id>.json`, written by the page (`/api/studio/brands`). The id is the name in
lower case with dashes. They are yours: updates never ship or overwrite them, and they are plain JSON — Claude Code
can make or change one if you ask ("make a brand profile for my cooking channel").

Frontier's engine never reads these files. When you pick a brand, the page fills in the same fields you would set by
hand, so a brand can never do anything the normal controls can't:

| Field | What it sets when you pick the brand |
|---|---|
| `name`, `color`, `emoji` | how it shows in the page only |
| `channel_name`, `niche`, `audience`, `language_note` | notes for you, and part of the script persona below |
| `style`, `auto_style` | the style (channel) and whether ✨ AI Style designs a look per title (`false` keeps every video on brand) |
| `voice` `{provider, voice_id, voice_name, gender}` | the voice, picked for that style when you press send (voice picks are per style) |
| `minutes` | the length |
| `avatar` `{id, seconds, count}` | the AI presenter, how many seconds it opens with (≤ 15) and how often it appears |
| `offer` `{slug, plugs}` | the product the video sells and how many times it is mentioned (1–2) |
| `persona` `{tone, rules_always, rules_never, notes}` | becomes the video's **extra instructions** — how the script talks |
| `character` `{text, image}` | the recurring cast and its picture (`characters/<file>` in `assets/`) |
| `features` `{key: true/false}` | the Options switches (keys as in `features.py`) |
| `outputs` `{subs, thumb, thumbn, desc, chapters, sources, sourcesn}` | captions burnt in, thumbnails and how many, the YouTube description with chapters and sources |
| `created`, `updated` | timestamps (seconds) |

What a brand cannot change, because the engine has no per-video switch for it: the language (it comes from the
style), fonts and colours inside the video, the thumbnail brief, a logo or watermark. For those, make the brand its
own style — ask Claude Code to copy a style into `styles/<brand>.json` and change it.
