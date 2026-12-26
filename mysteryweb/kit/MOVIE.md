# Movie mode — this film is about movies or TV shows

The order says `"mode": "movie"`. Everything in the online brief holds; **where this page says something else, this page wins.**
Film studios guard their pictures. So this film never stays on a movie clip, and still pictures stand between the clips.

## Length — the whole script
When the order also says `"length": "script"`, the film has **no length of its own: it is the person's whole script, read aloud.**
`minutes` in the order is only an estimate of that (2.6 words a second), never a target to cut to.
- Narrate the given script **in full**, in its order and in its words. Never shorten it, summarise it or drop a part to fit a length.
- Change a sentence only where a fact is wrong, a line cannot be said aloud, or a name needs its right spelling; say each change in
  `changes`. Chapters of 45 to 80 seconds still apply, as many as the script needs.
- The page counts the words: a narration with less than nine tenths of the given script's words is sent back.

## The sequence
Every shot of the film, from its first frame to its last and across the chapters, takes the next place in this row of eight.
After the eighth the row starts again:

**clip, still, clip, clip, still, still, clip, still**

- **clip** — any moving footage somebody else made: a film, a trailer, a TV show, an interview, a set video. **3 to 4 seconds, never over 4.0**,
  counted on screen (slow motion does not make it longer). A clip that speaks obeys the same limit, so choose lines that fit.
- **still** — a picture that does not play: a poster, a lobby card, a set or press photo, a portrait, a newspaper page, a photo of the real
  place, or a picture drawn for this film (a title, a number, a map). It may be moved over slowly, cut out, or have words arrive on it.
  A title or a countdown number of its own is a still and takes a still's place; words laid over a shot are not a shot.
- Two clips side by side are two different moments: another film, or places in the source at least 20 seconds apart. Never one scene cut in two.
- A still is never a frozen frame of the clip beside it. Choose posters, press photos and real photographs before frames of the film.
  Every still is used once, or comes back as a clearly different part of the picture.
- A still holds about 2.5 to 6 seconds. Where the voice needs longer on one subject, use two pictures, in the row's order.
- The film ends wherever the row happens to be. The row is never bent for a sentence: move the cut, or find another picture.

## Sitting 1
- Half of the shots are stills: a film of five minutes needs about 40 of them, a longer film more in proportion. Look for them now, and say in `footage` of the review what
  is there and what is thin.
- `[CLIP: who: words]` only for words that are said in under 4 seconds.

## Sitting 2
- Before you build, lay out all shots of the film in the row's order and choose the cuts so that no clip passes 4 seconds.
- Stills at least 1400 pixels wide where they exist, from real sources; each goes into the credits like a clip.
- Before `site/done.json`, write `site/shots.json`: every shot of the finished film in order, in seconds of the finished film, no gaps:
```json
[{"from": 0.0, "to": 3.6, "kind": "clip", "src": "mad max 2 trailer", "at": 34.2, "what": "the truck in the desert"},
 {"from": 3.6, "to": 7.4, "kind": "still", "src": "mad max 2 poster 1981", "what": "the poster"}]
```
  `src` is the source, the same word for the same source; `at` is the second in that source where the clip starts (clips only).
- Then `.venv/bin/python site/shots.py <the film's mp4>`. It measures the list against the film and draws `sample/topics/out/qc/shots_1.jpg` …:
  look at every row. A shot marked still that plays, or a clip that is not on the list, is a flaw in the film or in the list. Fix it until it
  says CLEAR. The page runs the same check and sends the film back when it does not.
- After any later change to the film, write the list and run the check again.
- In `weaker` or `unsure`, say plainly that short clips and stills lower the risk of a copyright claim and do not remove it.
