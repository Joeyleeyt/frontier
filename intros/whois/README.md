# P12 WHO IS — the fast "who is X" cold open

Learned 1:1 from heyiamlloyd's "Clean Documentary Editing" (the "Who is Daryl Morey" edit, 5.1 s). First replica:
Kim Yo Jong, 2026-10-15 (`~/Movies/Frontier samples/X-EDIT/WHO IS - Kim Yo Jong (1to1 heyiamlloyd).mp4`).

## The grammar (what makes it look like the reference)
| beat | picture | sound |
|---|---|---|
| 0.00–0.72 | a search page filmed in perspective (yaw −22°, pitch −8°): "Who is" + the first name typed in ≤ 4 steps; the autocomplete offers a famous NAMESAKE + "married to" (the joke), then typing goes on | beat drops at 0.22 s, key clicks |
| 0.72–1.00 | punch-in 1.25×: the full name, its last letters offered, the row picked (blue bar, pointer) | name 1 (a real person) |
| 1.00–1.48 | a desktop; window 1 opens with a spring push, windows 2 and 3 slam in from the sides in 2 frames | name 2, slams |
| 1.48–2.23 | dive into the middle photo: all soft, then the middle face snaps sharp (rack focus), sides stay blurred | whoosh |
| 2.23 → | real headline, the NAME boxed black (the page inverted inside the box) | name 3 |
| → | another outlet, the NAME boxed red (page × red) | name 4 |
| key | a headline with the KEY WORD boxed black — lands on the stressed vowel of the word in the real sentence | the real sentence + low hit |
| +0.55 | another outlet, the KEY WORD red, pulling back | whip |
| +0.20 → end | a public forum / Q&A page, key word boxed, slow pull-back | sentence tail |

Every shot is a CAMERA FILMING A MONITOR: textures on tilted planes, a blur map attached to the page (a focus band on
the search rows, an iris around the boxed word), whip arrivals that settle in ~3 frames, accelerating exits that the
next shot continues, chroma smear on the whips, an aperture grille on pages, an unsharp halo on text, and a
horizontal-heavy vignette (the edges ≈ 0.6 of the centre). Boxes hug the INK (cap top to descender), never the DOM
line box, and never swallow the line above.

## Run it
```
python3 -m intros.whois.run "Sam Altman" --about "CEO of OpenAI" --work ~/x/altman --out ~/x/altman/intro.mp4
```
Everything is cached in the work folder; `report.json` lists every source (photos + licences, headline URLs,
broadcasts) for the description. Single steps: `python3 -m intros.whois.photos|voices|pages …`,
`python3 -m intros.whois.film film_spec.json --stills` (frames to look at), `python3 -m intros.whois.mix mix.json`.

## Sources and rules
- Photos: Wikimedia Commons first (licence + credit kept), Bing via photofx when Commons is thin. The person = the
  face that recurs most (faceid YuNet + SFace); three different photographs AND different outfits (events).
- Voices: real people saying the name (TV news via the Internet Archive TV News Archive when YouTube refuses the
  Mac; YouTube captions route when it works), every cut whisper-verified, -16 LUFS each, names ≤ ~0.75 s.
- Pages: real article pages captured at DSF 6 (consent banners hidden, never accepted); a site that shows a bot check
  is skipped, never worked around (Reddit does — Quora and other open pages are used).
- Music: assets/music/whois/*.mp3 if present, else Epidemic (key in .env); the drop lands at 0.22 s.
