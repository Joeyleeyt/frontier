"""DOC_CRAFT v4 — outline + script craft for documentary titles (engine v6, bible STORYTELLING.md Part II).

Written as DELTAS to prompts.DOC_CRAFT_* v3 (prompts.py stays untouched; v3 remains selectable with DOC_CRAFT=v3).
v4 = one shared CORE + ONE shape block per title (storyshape.SHAPES, §26) + the plan lines of §27c + the story ->
picture/sound tags of §25 (they become job/beats.json through storyshape.write_beats).

Use (the integrator's hook in make_video._script_craft / generate_script, see ~/frontier_refs/v6/HOOKS/story.md):
    o, s, info = prompts_v4.craft(title, minutes, pinned=style.get("story_shape", ""))
    ... outline = claude(outline_prompt + o) ...
    s = prompts_v4.script_block(title, minutes, outline)       # re-read the outline's own SHAPE line
"""
import storyshape

DOC_CRAFT_V4_OUTLINE = """

DOCUMENTARY CRAFT v4 — how the best documentaries are built, measured on 15 of them. The channel's FORMAT above always
wins: its beat labels, chapter and clip notes, how it writes numbers, how it ends. Never add a heading the format
does not ask for. On HOW the story is told, this block refines the craft above; where they differ, follow this block.

PLAN LINES — before beat 1, notes for the writer (never narration). Any may say "none"; a plan line is never a
reason to invent.
SHAPE: [SHAPE] is suggested for this title ([WHY]). Confirm it or name the better one of EVENT, MYSTERY, IRONY,
JOURNEY, QUESTION, RANKING, LIST, LENS, SYSTEM, ESSAY, with one reason. Plan ONE shape; mixing two loses the thread.
STORY: what the title promises, every number and name in it with the fact it refers to; if part of the title has no
fact you are sure of, say so and plan what the facts support.
HOOK ENGINE: one engine of the shape (listed below) and the cold open's END LINE as written: the contradiction said
flat, a time-span gap ("For nineteen years nobody could say why."), a loss line, or a 2-3-word closer.
PROMISE: the roadmap the viewer can track, in one sentence ("Three decisions sank her: ..."; "N things"; "two ideas").
LOOPS: 2-4 open questions, each "question | beat it opens | beat it is paid". From minute one to the last beat at
least two are open; open the next before closing the last. A spoken "we'll come back to that" is paid in its own beat.
PAYOFFS: [NPAY] documented plants, each "plant (beat n) -> payoff (beat m)": an object with its everyday reason, a
dated photo or document, a nickname, a base number. The payoff sentence names the plant again.
MOTIF: one word or object said [NMOTIF] times with a new meaning each time, the last use flipped or literal.
BOOKEND: the cold open's image or line that returns at the answer, and in which beat.
[EXTRA_LINES]
BEATS — label each "BEAT n (m:ss–m:ss) NAME", then its facts, the concrete things on screen that prove them, and two
note lines: "TAGS: ..." (from the list below) and "EVIDENCE: public | secret | hypothetical" (public = real archive;
secret = an unfilmed scene the edit may reconstruct, labelled; hypothetical = a matte, sketch or imagined option).

1. Scope. Three minutes or less: ONE spine in 5-7 beats, background in two sentences. Longer: at most one sequence per
   1.3 minutes. Too much material: drop a whole sequence, never the links that answer the title.
2. The shape sheet below sets where each key beat sits (±5 points of runtime). Key beats only; skip one when the
   sources hold nothing for it.
3. Cold open: the first sentence is already the story — a real place, date, person or number from inside it; the
   country (and city when it matters) by sentence two; one hook engine run to its END LINE; then a breath (HOOK_END).
   Spoil the WHAT when that sells the WHO or HOW. Hold the person back one beat, then one label and one number. Plant
   2-3 things here that pay off late. Never a title, greeting, "in this video" or topic summary. About 60 words per
   35 seconds of hook: fewer words, more picture.
4. Every beat ends FORWARD — a cliff, a withheld noun, a hand-off naming the next target, a stinger — never a summary;
   the next opens on WHEN or WHERE. Action beats are the shortest, the consequence beat the longest, the exclusive
   material (a document, a recording, the find) in the middle with about twice the time.
5. Turns: in the middle a value flip every 20-30 seconds; one line of five words or fewer closes each sub-scene
   (VERDICT). A refrain planted three times and broken once near 40-45 % when the shape uses one. Name the category one
   sentence before a reveal, the thing itself in the next.
6. People: a stake person with ONE sourced private detail; in a long story the lead role passes between people; an
   institution is heard once in its own documented words. A real recording or quote: the narrator sets it up, the
   source finishes it (4-7 % of the runtime).
7. Ending: the answer is not the end — after it, what it meant; three or more cold-open words return in the last
   quarter; one line recasts the title; stop. No recap of the obvious, no moral cliché.
8. Truth (overrides every device): a device needs its facts in the sources — no source, no device. A composite or
   hypothetical person is disclosed once, plainly. "He doesn't know" lines and irony only when a source records who
   knew what. "No one knew" only when the record is really open, with who says so. No superlative or absolute without
   a source, no thought put in a head, no quote pinned on an outlet without its words. Picture notes hold only what a
   real photo, film or document shows.
9. TAGS (the edit and the music read them; the writer never narrates them): HOOK_END last cold-open line · DOOR a beat
   boundary after a forward line · VERDICT a <= 5-word line closing a sub-scene · TURN a "But" reversal · REVEAL the
   withheld name/answer · FACT_HOLE a "no one knew"/grief/fact block (never in the cold open) · QUOTE a real voice or
   document · SCORE_BLOCK the picture carries 12-40 s without narration (2-6 per long EVENT/MYSTERY/IRONY/JOURNEY film,
   at most one in a short one, none in explainers) · DECISION a yes/no that commits someone · SET_PIECE a reconstructed
   action scene · CALLBACK a planted thing returns · RECAP a summary walk · TIME_JUMP a dated jump · CLOCK a countdown."""

DOC_CRAFT_V4_SCRIPT = """

DOCUMENTARY CRAFT v4 — write it like the best documentary narrators. The channel's FORMAT above always wins: its
chapter lines, clip lines, how it writes numbers and its last line. Never a heading, label or stage direction the
format does not ask for. The plan's lines (SHAPE, HOOK ENGINE, PROMISE, LOOPS, PAYOFFS, MOTIF, BOOKEND, TAGS,
EVIDENCE) are notes for you: never narrate them as notes. Never a pause or hold marker; pauses come from punctuation.

1. Open on the plan's hook engine. Sentence one is concrete (a place, a date, a person or a number from inside the
   story), the country by sentence two. The hook's sentence shape: a long premise, one or two short punches, a long
   escalation, the open question or the contradiction, a tiny closer — then the plan's END LINE. About 60 words per
   35 seconds of hook. Never "welcome", "in this video", "have you ever wondered", "this is the story of" as an opener.
2. Promise: say the plan's PROMISE in one sentence the viewer can track, right after the hook.
3. Tense: tell the story in the PAST tense. The PRESENT tense only for a cold open set inside a moment and for the two
   or three most dramatic runs (the night, the act, the reconstruction), each run at least four sentences, then back
   to the past. Explainers and essays (QUESTION, RANKING, LENS, SYSTEM, ESSAY, a LIST of mechanisms) may run present.
4. Rhythm: LONG-LONG-SHORT. One to three sentences that load (15-25 words), then a landing line of 2-8 words. Never
   more than five sentences over 18 words in a row. Average 9-17 words: explanation 13-15, drama 9-10. A sentence over
   30 words only for a catalogue of names or places. Lines of five words or fewer are 5-25 % of the sentences; three
   of them in a row at most once a chapter. A verbless line only for a name, a date, a number, a verdict or an answer.
5. Turns: "But" or "Yet" only when fortune reverses, never twice in a row, short and after a long sentence. About one
   sentence in ten opens with a turn or time word, or a turn line ("In reality," "Officially," "That's why," "Now
   remember,") at least every 45 seconds. Signposts at most three per ten minutes: "As it turned out," "none other
   than," "And sure enough." Never "ironically", "the irony", "here's the twist".
6. Questions are doors: at most one per two minutes outside the hook, each answered by the very next sentence, which
   is shorter than the question ("So what was in crate 17? Rifles."), or a planned loop with its horizon ("we'll come
   back to that year"). Never sentence one, never rhetorical filler, never "little did they know".
7. Exits and entries: every beat ends forward (a cliff, a withheld noun, a hand-off, a stinger); the next beat's first
   sentence says when or where ("Rotterdam, 1963." / "A year passes."). Before a reveal, name the category first
   ("Something in the bow had never been inspected."), the thing itself in the next sentence.
8. Payoffs in words: a planted object gets its own short sentence with its count or state; its payoff names it again
   ("the same ... that ..."). The MOTIF word as planned, the last use flipped. Three or more of the cold open's words
   return in the last quarter, the last of them in the final paragraph.
9. Numbers: at most five per hundred words (years that date a scene do not count), each with its consequence, a
   contrast or a felt second scale within two sentences ("the length of three city blocks"). In the emotional
   passages, scale by comparison instead of figures. The same figure for the same thing everywhere.
10. Person: third person for the story. "You" at most in one two-line pivot late in the film. First person only at the
    frames (a verdict), never inside the evidence.
11. Hedge every surprising claim and every motive with who holds it; dates, numbers and deaths flat. "No one knew."
    only when the record is open — and say who says so.
12. Write for the picture with the plan's facts only: three of four sentences name a person, place, date, object or
    document; names, not pronouns, at paragraph starts; positions before motion; a journey has both ends. A detail the
    plan does not give (a watcher, the weather, a weekday, how a room looks) is an invention: show a real document.
13. Feelings belong to the people in the story, shown by what they do. No judgment word in a sentence about a death.
    Never: shocking, horrific, tragic, chilling, heartbreaking, incredible, evil, monster. Irony is a short flat
    sentence that repeats the set-up's own word.
14. Ending: the answer, then what it meant; the last line recasts the title, then stop. No summary, no moral cliché,
    no three-fragment slogan, no "it still stands today" formula.
15. Truth and length: no fact, quote, scene, sound or description that is not in the plan or the sources, and no
    figure you compute yourself. A rule here never licenses a fact: when a move needs one you do not have, skip the
    move. The length comes from scope: cut a whole detour, never the joints, the turns or the forward lines."""

# shape-specific lines for the SCRIPT (the outline gets the whole sheet from storyshape.shape_block)
SCRIPT_SHAPE_NOTES = {
 "EVENT": "EVENT: a climax-eve or trailer cold open, then 'To understand how..., we have to go back to...'; the act in slow time, present tense allowed there; the price after it is at least a quarter of the film.",
 "MYSTERY": "MYSTERY: the cold open in the present tense inside the doomed routine or over the remains; from the vanishing on, PAST tense; the false lead stated as what people suspected, with who; the reconstruction re-uses the cold open's first words; end on what changed because of it.",
 "IRONY": "IRONY: the viewer learns the hidden side early as a dated, sourced beat; from then on let scenes be read twice — never point at the irony, state the fact flat.",
 "JOURNEY": "JOURNEY: the odds line, then one need per beat, each solution exposing the next; progress numbers as a ledger; the verdict answers the hook's odds in its own words.",
 "QUESTION": "QUESTION: the question and three candidate answers in the hook; the obvious answer first, fully; each next answer opens 'If ..., then who ...?'; the rule from beat 2 explains the end.",
 "RANKING": "RANKING: each case ends cleared or not, with a spoken tally ('One down.'); the verdict says the title phrase once.",
 "LIST": "LIST: say the number of items in the promise; one template per item; each item's last line hands off forward without naming the next item; a closing sentence re-lists every item in order.",
 "LENS": "LENS: the thesis in one sentence, a voiced objection, then one chapter per lens rule; a scored verdict per half.",
 "SYSTEM": "SYSTEM: a composite person only when disclosed in the promise; scene and system alternate; the midpoint says the obvious goal is not the finish line.",
 "ESSAY": "ESSAY: win and threat alternate in the hook; the flashback ends where the open began; the dangers as a numbered agenda; the last two sentences: what stayed the same, what changed.",
}

# D1-D15 of v3 as amended by the bible's §27b, plus D16-D24 (§27c). Same 0/1/2 scoring as scriptdoctor's v3 doctor.
DOCTOR_CHECKLIST_V4 = """D1 TITLE — the story the title names (or the chain that answers a how/why title); every number and name in the title appears with what it refers to.
D2 COLD OPEN — sentence one concrete (place, date, person or number from inside the story); the country by sentence two; one hook engine run to its end line; the person held back one beat; no title, greeting or topic summary.
D3 SHAPE — the plan's SHAPE sheet is followed (EVENT: act at 45-65 %, after-act >= 25 %; MYSTERY: the find ~70 %, the bookend after it; QUESTION: the real answer ~40 %; RANKING: the verdict ~77 %; LIST: the strongest item in the middle).
D4 EXITS — every beat ends forward (a cliff, a withheld noun, a hand-off, a stinger), never on a summary.
D5 TURNS — "But" only on a reversal, never twice in a row; >= 8 % of sentences open with a turn or time word, or a turn line every <= 45 s; a value flip every 20-30 s in the middle.
D6 SUSPENSE — a clock, a warning nobody acted on or a reversal before the act; "what one side does not know" only when the texts record it.
D7 THE ACT / THE FIND — slow time; the picture carries it; the result in a short line after it.
D8 PLANTS — the plan's plants pay off by name.
D9 PEOPLE — named only if they return, cause something or the name is the detail; a stake person with one sourced detail; a fate for everyone named twice.
D10 NUMBERS — <= 5 per 100 words (scene years excluded), each with a consequence, a contrast or a felt second scale.
D11 PICTURE — three of four sentences name something the edit can show; names at paragraph starts; positions before motion.
D12 VOICE — the story in the past tense, the present only in the cold open and 2-3 set-piece runs (explainers may run present); mean 9-17 words; <= 4 sentences over 30 words per 1,000; no run of 6 sentences over 18 words; short lines 5-25 %.
D13 RESTRAINT — no judgment word about a death; no blocklist word; irony flat; hedges with who holds them.
D14 CLOSE — the answer, then what it meant; the last line recasts the title; no summary, moral or slogan.
D15 FORMAT AND TRUTH — markers untouched; no pause marker; inside the length band; no fact that is not in the draft, plan or sources; no invented texture, superlative, quote or thought.
D16 SHAPE PLAN — the plan names one shape and its key beats sit inside their % bands (±5 points).
D17 HOOK ENGINE — the cold open runs the named engine to its end line, then a breath; no title before the promise.
D18 ROADMAP + LOOPS — a promise the viewer can track; >= 2 loops open at every beat boundary; every "we'll come back" paid in its own beat.
D19 ENTRIES — each beat's first sentence says when or where.
D20 RHYTHM — long-long-short; >= 1 line of five words or fewer per minute in drama.
D21 PAYOFF LEDGER — every planned plant appears twice (plant + named payoff); the BOOKEND returns.
D22 MOTIF — the motif word appears as planned, the last use flipped.
D23 QUESTIONS AS DOORS — every "?" answered by the next sentence or a planned loop; <= 1 per 2 min outside the hook.
D24 REAL VOICES — a planned real recording sits after its set-up line and is not paraphrased."""


def _npay(minutes: float) -> str:
    n = max(2 if minutes <= 4 else 3, min(14, round(minutes / 3)))
    return f"{n}" if minutes <= 4 else f"{n}-{min(14, n + 2)}"


def _nmotif(minutes: float) -> str:
    return "2-3" if minutes <= 4 else ("3-5" if minutes <= 10 else "4-8")


EXTRA_LINES = {
 "EVENT": "REFRAIN: a documented phrase that repeats three times and breaks once, or none.\nCLOCK: the dated countdown from the sources (years -> days -> hours), or none.",
 "MYSTERY": "FALSE LEAD: the suspicion people really voiced (with who), planted by ~32 % and turned at the end, or none.",
 "IRONY": "IRONY: who was in the dark and who knew, as the sources record it, and the beat where the viewer learns it.",
 "JOURNEY": "LEDGER: 4-6 progress numbers (distance, days, supplies) from the sources.\nCLOCK: the time unit and where it shrinks.",
 "RANKING": "SUSPECTS: the elimination order.\nRULES: 2-4 questions the viewer can apply to every case.",
 "LIST": "ITEMS: the N items in their order (second-strongest first, strongest in the middle, third-strongest last), each with its dated evidence.",
 "QUESTION": "RULE: the one constraint that explains everything, stated in beat 2.",
 "SYSTEM": "COMPOSITE: is the person real (named) or a composite? A composite is disclosed in the promise.",
}


def craft(title: str, minutes: float, pinned: str = "", shape: str = "") -> tuple:
    """(outline block, script block, info) for one title. info = storyshape.pick_shape(...) (shape, why, engine...)."""
    info = storyshape._info(shape, "given") if shape in storyshape.SHAPES else storyshape.pick_shape(title, pinned)
    sh = info["shape"]
    o = (DOC_CRAFT_V4_OUTLINE.replace("[SHAPE]", sh).replace("[WHY]", info["why"])
         .replace("[NPAY]", _npay(minutes)).replace("[NMOTIF]", _nmotif(minutes))
         .replace("[EXTRA_LINES]", EXTRA_LINES.get(sh, "")).replace("\n\nBEATS", "\nBEATS"))
    o += "\n\n" + storyshape.shape_block(sh, minutes, title)
    return o, script_block(title, minutes, shape=sh), info


def script_block(title: str, minutes: float, outline: str = "", shape: str = "") -> str:
    """The script block; after the outline exists its own SHAPE line decides the shape notes."""
    sh = shape or storyshape.pick_shape(title, outline=outline)["shape"]
    note = SCRIPT_SHAPE_NOTES.get(sh, "")
    if sh == "LIST" and "true" in str(title).lower():
        note += " Each item " + storyshape.LIST_TRUE_ITEM.split("each item ", 1)[-1]
    return DOC_CRAFT_V4_SCRIPT + ("\nTHIS FILM'S SHAPE — " + note if note else "")
