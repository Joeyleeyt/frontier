# Frontier Thumbnail Engine — AI-avatar channels

Learned 2026-10-21 from the thumbnails of the top three videos of 48 of the strongest English AI-avatar channels in the
avatarchannels.com library (144 thumbnails; channel medians 3k-644k views, these videos 48k-6.4M views, median 23x
their channel's median), against the top three of 14 failing channels (42 thumbnails; channel medians under 400 views).
Faces were measured with YuNet (the face box runs from the brows to the chin), the words with macOS Vision OCR (a line's
box is about its capital height), everything else was labelled picture by picture by Claude vision. Shares are "of 144"
unless "weak" is named. Study material: ~/frontier_refs/thumbs_1021 (sheets, measures.json, labels.json — not shipped).

The video's idea always comes from the channel. This engine supplies the packaging: the recipe, the words, the face.

## 0. THE NINE RULES

1. **One host — the channel's own face — and big.** A host is in 94 %, one person in 91 %. The face box is 39 % of the
   picture's height (p25 31 %, p75 46 %; never under 25 %), framed chest-up (73 %), the eyes in the upper third (face
   centre at y 0.33).
2. **On a side, not in the middle.** Face centre at x 0.20-0.30 (left, 33 %) or 0.70-0.82 (right, 49 %); centre only 12 %.
3. **Looking into the lens** (77 %), with an expression that sells the title (§3). A host looking at the thing works
   only while using it.
4. **The thing the video is about, large.** Large 49 % or dominant 27 % — in the host's hands (24 %), pointed at (28 %),
   or being poured, cut, used (6 %). Weak channels: no thing at all in 21 % (strong 6 %).
5. **2-5 words, ALL CAPS** (90 % caps; median 4 words on 2 lines; 3 words is the most common). Weak channels write more:
   p75 9 words, 10+ words in 24 % (strong 11 %). The words add the hook — they repeat the title in 8 % (median overlap
   with the title's words: 33 %).
6. **Huge type.** The tallest line is 18 % of the picture's height (p25 15 %, p75 21 %), the smallest 14 %; no line
   under 12 % — at 168×94 (YouTube's list on a phone or a sidebar) that is still an 11 px capital.
7. **White letters, black edge, one accent.** White 76 %, yellow 38 %, black 26 % (on a light band or box), red 19 %.
   Black outline 59 %, drop shadow 55 %, a coloured box behind the words 25 %, a full-width band 17 %. One word or
   line in the accent colour in 66 % (yellow on white type; red or yellow in a band).
8. **Words on the other side from the face** (78 %), mostly across the top (top 42 %, top-left 19 %, top-right 8 %),
   never over the face (1 of 138).
9. **One real, bright, sharp photograph.** Photo-realistic 99 %; the host's home or workplace 46 %, the topic's real
   place 20 % (a store aisle, a garage, a plane), outdoors 17 %, a plain field 8 %. Warm indoor (38 %) or daylight
   (37 %); dark and dramatic only for danger and folklore (12 %; weak 17 %). Saturated: mean saturation 0.40, contrast
   (5th-95th luminance) 0.90.

**At most one device** to steer the eye: an arrow to the thing (straight 24 %, curved 14 %), a red circle or X (8 %),
a price badge (8 %). 37 % use none. Among the 40 biggest outliers (25x-1188x their channel's median) the arrow is
the most common device (23 of 40) and pointing the most common gesture (15 of 40).

## 1. THE RECIPES

**T1 · The host and the thing — 42 % (weak 38 %).** The host chest-up on one side, the thing large on the other or in
their hands, 2-4 words across the top or over the thing's side, white with a yellow accent word, often an arrow from the
words to the thing. The workhorse of every niche. *Examples: "DO NOT BUY" (an Amish farmer's finger on a watermelon's
navel, 1188x), "NO GUN NEEDED" (a retired cop by a barred window, 353x), "NEVER SELL!!!" (hands up beside a cut-glass
bowl, 260x), "WORTH $2,400?" (a farmer holding a rusty wrench), "BUY THIS INSTEAD" (a butcher with a cheap cut).*

**T2 · The headline band — 13 % (weak 2 %).** A full-width band across the top — white, yellow or the channel's colour —
with black or red capitals ("MAMA'S OLD TRICKS", "10 SMALL-PAN DINNERS", "DO THIS EVERY TIME"); sometimes a second band
at the bottom with the payoff ("NO POTS TO WASH"). The host and the thing fill the photo under it. Cooking, seniors'
food, travel, mechanics.

**T3 · The label sticker — 19 % (weak 26 %).** A red box (white capitals, often a little tilted) naming the insider
trick — "ITALIAN TRICK", "JAPANESE SECRET", "RESTAURANTS HATE THIS", "AVOID THIS!" — and a curved arrow from it to the
thing; the host often with a finger to the lips. Heritage cooking and fix-it channels.

**T4 · The portrait and the words — 10 % (weak 26 %).** The host's face alone, calm or serious, and 4-7 words in 3-5
condensed lines on the other half, white and yellow ("NEVER HELP THESE PEOPLE IN YOUR OLD AGE"). It works ONLY for
wisdom and life-lesson channels (elders, ageing, relationships); elsewhere a talking head with words is the weak
channels' look.

**T5 · The grid — 12 %.** Numbered tiles of the items (1-6 or 1-10) beside the host pointing at them, or 2-4 panels side
by side (the cats by coat colour, three hybrid engines); the words short and lower case or caps across the top
("throw it out now."). List videos.

**T6 · The map or the headline — 4 %.** A map with the place glowing red and the host pointing ("DON'T GO HERE!"), or a
news-style collage with the date. Rules, money and geography channels.

## 2. THE WORDS

They never retell the title; they are the part of the hook a glance can take in:
- **A command or a warning:** BUY THIS INSTEAD · DO THIS TONIGHT · STOP BUYING SOAP · TURN IT OFF · NEVER BOIL BEANS
- **A result with a number:** 40 YEARS NOT ONE BUG · CLEAN 75% FASTER · $6 = 1 YEAR · ONLY 4 FOODS
- **A price question:** WORTH $2,400? · ($4.99) BUY THIS INSTEAD
- **The insider label:** ITALIAN TRICK · OLD FARM TRICK · MAMA'S OLD TRICKS · RESTAURANTS HATE THIS
- **Curiosity:** THEY LOVE THIS! · WHY IS THIS BANNED? · NOBODY PLANTS IT · ABSOLUTELY NOT!
- **The audience or the deadline:** BUY BEFORE WINTER · IF YOU WERE BORN 1950-1965 · AFTER 70 IT DOESN'T MATTER

One accent: the word that carries the emotion (WINTER, NOT!, THIS!, NOBODY, WORTH). Numbers stay digits. Another language
keeps the same count of words, not the same words — a long German noun counts as two, so drop one; diacritics and
capitals are spelled exactly (Ü, ß → SS in caps, Ř, Ł).

## 3. THE HOST'S FACE

Match the title's emotion (labels of the 144; the outliers lean serious and pointing):
- **Serious, pointing at the thing** (the most common pair) — warnings, "do not buy", "worth it?", rules.
- **Warm smile, holding the thing** — recipes, comfort, gifts, "easy" promises.
- **Finger to the lips** (11 %) — secrets, tricks, "restaurants hate this", "buy quietly".
- **Shocked / hands up** — "never sell", "they're dumping them", a price reveal.
- **Stern, arms crossed or a raised hand** — "we refuse", "never accept this", "absolutely not".
- **Moved, tender** — loss, love, the last years (pets, family).
Eyes into the lens. The same person as in the videos — the viewer learns the face.

## 4. FORMAT → RECIPE (channels_engine/formats.json)

big-trick-list → T3 or T1 · wrong-way-fix → T1 (the wrong way crossed out) · never-again-old-method → T3 ·
home-fix-system → T1 · uses-list → T1 (the thing in the host's hand) · buy-list → T1 in the store ·
costly-habits → T5 or T1 · hidden-meaning → T1 (the animal and the behaviour) · insider-verdict → T1 with a price
question · rules-explainer → T6 or T2 · truth-test → T1 ("why is this banned?") · elder-lessons → T4 ·
audience-recipes → T2 with a payoff band.

## 5. WHAT THE WEAK CHANNELS DO

They copy the look — the same fonts, outlines and arrows — and miss the parts that make a viewer click:
- **Too many words:** 3-5 lines, 9+ words ("EAT THESE 7 FOODS TO BRING YOUR 'DEAD' HAIR BACK BACKED BY SCIENCE").
- **No thing to look at:** a host and a block of text (26 % vs 10 %), or a vague object nobody can name at a glance.
- **Clutter:** price stickers, red X's, logos and badges at once (badges 17 % vs 8 %, red X 12 % vs 4 %).
- **Dark, muddy scenes** where the subject disappears on a phone (17 % vs 3 %).
- **Credentials as the hook:** white coats and stethoscopes on health channels — and the honesty rule forbids them anyway.

## 6. HOW FRONTIER MAKES ONE

1. **Concepts (Claude):** for each video, 2-3 different concepts from the recipes above and the channel's own
   references — the recipe, the words (2-5, the channel's language, one accent word), the host's expression and
   gesture, the thing, the place, the side, one device or none.
2. **The picture (one image model, image to image):** the host's photograph is image 1 — the identity — and one of the
   reference channels' best thumbnails can be image 2 for the look only (never its people or words). The prompt fixes
   the face's size and side, the words' place, size and colours, and asks for a real photograph. GPT Image 2 first (kie,
   then Algrow, then Siray's GPT Image 2.5 Flare), Seedream 5 Pro, then nano-banana.
3. **Checks before it is shown:** the face is the host's (faceid ≥ 0.45 against the photograph; SFace's own line is
   0.363), the face is big enough (box ≥ 20 % of the height) and not cut by the frame, the words read back exactly
   (spelling, accents, nothing extra), nothing important cut at the edges. A miss is drawn once more; words that still
   come out wrong are set by code on the same picture with the text painted out.
4. **Delivery:** 1280×720 JPEG under 2 MB, all variants kept; the picked one becomes the video's thumbnail.png and the
   others thumbnail_2/3 for YouTube's Test & compare.
