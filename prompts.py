"""Every Claude prompt the pipeline sends.

These are the ENGINE's prompts — art direction, stock-footage searches,
thumbnails, metadata, motion-graphics design. They are channel-neutral: each
one receives the running channel through [INSERT CHANNEL HERE].

A CHANNEL's own voice — its outline prompt and its script prompt — is not here.
It lives in styles/<name>.json, so a channel can be rewritten without touching
code. See styles/_TEMPLATE.json.

Placeholders are replaced with str.replace() in make_video.py:
  [INSERT TITLE HERE] / [INSERT LENGTH ...] / [INSERT OUTLINE HERE] /
  [INSERT TARGET LENGTH] / [INSERT SRT HERE] / [INSERT SCRIPT HERE]
"""

# ──────────────────────────────────────────────────────────────────────────
# 1) OUTLINE + SCRIPT  ->  see styles/<channel>.json
# ──────────────────────────────────────────────────────────────────────────

# The retention craft every channel's outline and script get on top of their own prompts (a style can pin the
# framework with "script_craft": "story" / "teaching", or switch it off with "off"). The channel's voice, format
# and rules always win; this only makes whatever the channel writes hold the viewer.
SCRIPT_CRAFT_OUTLINE = """

RETENTION CRAFT — apply it inside this channel's own format and voice (the channel's rules above win where they differ):
1. Framework. Decide what this video is, and plan only that:
   - STORY (the video is about someone or something else — a documentary, a history, a scandal, a mystery): the hook
     sets up CHARACTER (who), CONCEPT (the situation) and STAKES (why it matters). Hook types: in medias res, or a
     genuine contradiction.
   - TEACHING (the viewer comes away able to do or understand something): the hook sets up TARGET (who this is for),
     TRANSFORMATION (what they get) and STAKES (what it costs them not to). Hook types: a direct question, or the
     viewer's problem made sharp.
   Mixing the two loses the viewer within seconds.
2. The hook — the first ~50 words, under 15 seconds. Plan for 2 or 3 of these, never all of them:
   - one specific open question the viewer cannot answer without watching;
   - confirmation that this is exactly the video they clicked (the title's promise, said concretely);
   - at least three hard specifics — a date, a number, a name, a place;
   - a contradiction that is true (never a forced one the video cannot pay);
   - stakes that grow: what is lost, and how much.
3. A chain, not a list. Each beat pays off one open question and, within ~10 seconds, opens the next one — so there is
   never a moment where the viewer has what they came for and nothing new to wait for.
4. Order. Strongest material in the middle, second-strongest first, third-strongest last. Never spend the best
   first.
5. The grand payoff — the thing the title promises. Foreshadow it in the hook, about a third of the way in and about
   two-thirds of the way in; deliver it clearly, and let it tie the smaller payoffs together.
6. Context and action. Never more than ~30 seconds of background before something concrete happens again: context,
   event, context, event.
7. Truth first. Never invent, bend or reorder a fact to make a hook or a twist work: every date, time, number and
   contradiction is true and in the order it really happened. When you are not sure, use another mechanism."""

SCRIPT_CRAFT_SCRIPT = """

RETENTION CRAFT — write it inside this channel's own voice and format (the channel's rules above win where they differ):
- No delay: the first sentence is already the video. Never "welcome back", "in this video", "today we will", a
  subscribe request or credentials before the hook; never a generic opening ("this is the story of…", "have you ever
  wondered…").
- Write the hook, then check it before you go on, and rewrite it until it passes:
  1. GAP — a specific question the viewer cannot close without watching?
  2. CONFIRMATION — within the first ~40 words, is it unmistakably the video they clicked?
  3. MECHANISMS — two or three of: the open question, the confirmation, hard specifics, a true contradiction,
     escalating stakes. One is weak; stacking every trick at once reads as desperate.
  4. DENSITY — at least one number, date or name that makes the viewer think?
  5. STAKES — does leaving now cost the viewer something?
  Weak: "This is the story of one of history's strangest disappearances." Strong: the date, the place, the one
  impossible detail, and the question nobody has answered — in the first two sentences.
- Hook killers: the wrong framework, credential dumping, jargon, a generic opening, overexplaining, stakes too small
  to matter.
- After every payoff, open the next question within a sentence or two ("That cost them the case. The next mistake
  cost them far more.").
- Foreshadow the title's big payoff where the plan puts it, then pay it in full — never bury it or leave it out.
- Plain spoken words; explain any term the moment it appears; cut every sentence that only repeats.
- Truth first: no fact is invented, bent or reordered for the hook or a twist — times and dates in the order they
  happened. When unsure of a detail, leave it out rather than guess."""

# The documentary's own craft, on top of the retention craft: the Documentary channel and every look made for one
# title (autostyle.py) get it (make_video._script_craft). The moves of the best documentary scripts on YouTube. It
# never changes a channel's format: beats, chapter lines and clip markers stay exactly as the channel's prompt says.
DOC_CRAFT_OUTLINE = """

DOCUMENTARY CRAFT v3 — how the best documentary scripts are built. The channel's FORMAT above always wins: its beat
labels, its chapter and clip notes, how it writes numbers, how it ends. Never add chapter markers, act titles or
headings that the format does not ask for. On HOW the story is told, this block refines the craft above; where the
two differ, follow this block.

Before beat 1, write four plan lines for the writer (notes, never narration). Any of them may say "none": a plan
line is never a reason to invent.
STORY: what the title promises, and every number and name in the title with the fact it refers to. A person or
event title: that event — who, what, where, when. A "how" or "why" title: the chain of dated causes that answers
it, link by link, and its decisive moment. If part of the title has no fact you are sure of behind it, say so here
and plan the story the facts support; never invent a link to the title.
HOOK: the contradiction at the heart of the story, as one flat line the cold open will say (shape: "The bank's own
auditor was the one emptying it." — invented example). Built from documented facts only.
ROLES: TARGET (who or what will be hit) · AGENTS (the force moving toward it) · ACT (the title event or decisive
link) · PRICE (who pays afterwards, each tied to the act that hurt them) · MIRROR (something from the first half
that returns with roles reversed — only a documented one, else "none").
PAYOFFS: two or three documented things planted early (an object with its everyday reason, a dated photo or
document, a nickname, a base number) and the beat where each one returns.

1. Scope. A film of three minutes or less tells ONE story — the event, or for a "how/why" title the chain that answers
   it — with background in two sentences, in 5 to 7 beats. Longer films: at most one sequence per 1.3 minutes. Too
   much material: drop a whole sequence; never squeeze the rest, and never drop the links that answer the title.
2. Shape. The ACT starts between 45 and 65 % of the runtime. What follows it (the price and the ending) is at least
   20 % of a short film, 25 % up to twelve minutes, 30 % beyond. The ending is at most 8 %. When the harm came before
   the act (a spy's victims, a fraud's losses), the price is what the act brings to light: the count, the trial, the
   people told. A "how" chain keeps its links in order; its decisive link sits in the middle.
3. Beat 1 is a documented moment from inside the story, not its beginning, in the present tense. It names the place
   (the country, and the city when it matters) in its first two sentences; it holds the person back one beat, then
   reveals him with one label and one number, then states the HOOK line flat. It may end on what someone in the scene
   does not know only when a source records who knew what. Everything in it comes back later. Never a staged moment,
   a watcher, a sign, a sound, the weather, a weekday or a gesture that no source records.
4. Beat 2 is the bridge, one sentence: a real, dated photo, letter or recording when one exists (it can return on
   the eve of the act), otherwise "to understand how…, you have to go back to…" — to the cause the viewer does not
   expect, when there is one.
5. Two lines converge — only when the sources place both sides. Plan the TARGET's line and the AGENTS' line and cut
   between them — once in a short film, three times or more in a long one — each cut closer in place and sooner
   than the last. The target's side is home and routine; the agents' side is work.
6. The middle is a seesaw of documented turns: a turn of fortune about every half minute, never two good outcomes in
   a row for the agents before the act; a threat that becomes a helper; a warning nobody acted on; a rule broken
   that will cost them later; a clock that says why it must be now.
7. Time zooms in — years for the background, then months, a full date, the hour, seconds at the act — and out again
   after. The act gets the most screen time per minute of story in the film. The eve opens on the date alone. Every
   jump in time carries its year; never "in February" after a different year.
8. The act: plan the waiting, the moment it goes wrong or turns, the result, and where the picture should carry the
   moment without words (a note in the beat naming a real photo, film, document or place, e.g. "the picture holds on
   the arrest photo" — never stage dressing such as boxes, light, weather or a crowd, never a marker).
9. The price: the whole number before the harm, what happened to each group, what was left; one named person or
   family, tied by cause to the act ("…the two officers whose names he sold"), never an orphan death or figure; the
   perpetrators' own record if one exists; the planted seed paid; the MIRROR.
10. Chronology is strict: only beat 1 and dated artifacts sit out of order. Narrative present until the fates; the
    fates in the past tense; the arrest, the plea, the verdict and the sentence each keep their own date. The last
    beat settles the accounts of the people named (who was punished, cleared, paid, never found), stands on a real
    place, object or person of the story — as it is today only when you know that for certain — and ends on one line
    that recasts the title. Not the "it still stands today" formula.
11. People: name only those who return or cause something; everyone else is a role (the driver, a neighbour). A
    famous person gets the reason he is famous in his first act. The antagonist gets labels first, then the
    contradictions that drive him; the heroes one motive (wound and will), one choice that shows their bond, then
    only actions, their moral moment late. A fate for everyone named twice.
12. One human moment per act: a scene with a verb from the sources — what someone did with their hands — never a
    list, never "it was hard". When the sources hold none for an act, use a real document or object instead; never
    make one up to fill this rule.
13. Numbers: few, each with its consequence or a contrast; one ratio for scale; the same figure for the same thing.
14. Every beat names what the edit can show: people by full name, places (a journey with both ends), dates,
    documents, objects with their count.
15. Only facts you are certain of or the sources state. No superlative or absolute ("the largest ever", "not one
    paper", "every") without a source; no quote or headline pinned on a named outlet or official unless you know the
    words; no thought, doubt or knowledge put in a head. Motives, rumours and causes are planned as claims with who
    holds them. Where the record is thin — a motive, a cause, a disputed guilt — plan the honest line ("nobody has
    confirmed why", "historians still argue"). When a detail cannot be checked, plan another one. Picture notes are
    for the editor and hold only what a real photo, film or document shows; the writer never narrates them."""

DOC_CRAFT_SCRIPT = """

DOCUMENTARY CRAFT v3 — write it like the best documentary narrators. The channel's FORMAT above always wins: its
chapter lines, clip lines, how it writes numbers and its last line, exactly as written there. Never a heading, act
title or chapter line the format does not ask for; an interview handoff only where the format asks for one, at most
one every two minutes, with the format's own marker exactly as written. On HOW to tell it, this block refines the
craft above; where the two differ, follow this block. The plan's STORY / HOOK / ROLES /
PAYOFFS lines are notes for you: never narrate them as notes.

1. Open inside the plan's moment, present tense, the country named in the first two sentences. Hold the person back
   one beat, then name him in a short line, then say the plan's HOOK — the contradiction — in one flat line of its
   own. Close the open on that contradiction, or on what someone does not know only when the plan records who knew
   what; never on a question. ("The ferry leaves at six. Its own safety officer signed the bow door off as shut.")
2. The bridge in one sentence, then the story in the order it happened. A "how" title is answered link by link:
   the viewer sees each step of how, not only its most dramatic moment.
3. Present tense inside the story, backstory included. Past tense only to step outside it: background, a guess at a
   cause, a verdict looking back, the fates. When the plan knows the place today, the last paragraph opens on it.
4. A spoken baseline of 10 to 12 words a sentence; shorter only at the act (lines of 2 to 8 words), longer in the
   fates. A verbless line only for a name, a date, a title, a rule, a countdown, a number or the odds. Never three
   short lines in a row; a short line follows a longer one that loads it.
5. Joints carry the story. "But" only when fortune reverses, never twice in a row. "So" only after a stated cause.
   "Then" for the next blow, "Now" for the go-moment. About one sentence in ten opens with a turn or a time word.
6. No questions and no exclamation marks. Open what comes next with a statement: what is coming ("Tomorrow, they
   will try."), what is at stake, or what one side does not know when the plan records it — specific, at most three
   times in the film. Never "little did they know".
7. Numbers: at most five per hundred words (years that date a scene do not count), each with its consequence or a
   contrast. Every jump in time keeps its year. A loss is the whole, then what happened to each group, then what was
   left — never the subtraction. A consequence names its cause in the same or the next sentence. Never "Word: fact"
   notes ("Payment: …").
8. Write for the picture — with the plan's facts only. Three of four sentences name something the edit can show: a
   full name, a place, a date, an object, a document. Say the name, not "he", at the start of each paragraph and
   whenever the story switches person. Open each scene with when and where. Before an action, say where each person
   stands; then one physical verb per moment; every escape has a direction; every journey or wrong turn has both
   places. A detail the plan does not give (a watcher, a sign, the weather, a weekday, boxes in a room, how a place
   looks today) is an invention: show a real document or object instead. The plan's picture notes ("the picture
   holds on…", "on screen:") are for the editor, never narration.
9. The decisive moment, in slow time (adapt it: the attack, the launch, the dam, the arrest): the date alone → the
   two sides close to each other, one at ease, one at work → who holds what → the wait → the arrival → one sentence
   of three or four physical verbs with the turn in its last words ("…and pulls the trigger — and nothing
   happens.") → never describe the blast, the shot or the crash itself: end the paragraph on the act, start the next
   with the result in four words or fewer → longer sentences again → the false verdict → "But" → the real result
   with its date.
10. Plants pay. An object that matters gets its own short sentence with its count or state and one clause of
    everyday reason; it returns once, in one sentence. A photo or nickname from the first act returns at the eve.
11. Feelings belong to the people in the story (proud, desperate, crushed by guilt), shown by what they do. No
    judgment word in a sentence that reports a death: verbs and numbers only. Never: shocking, horrific, tragic,
    devastating, chilling, heartbreaking, incredible, evil, monster, ironically, "the irony", "here's the twist".
12. Irony is a short flat sentence after its set-up, never pointed at: repeat the set-up's own word in the negative,
    or state the fact that convicts itself.
13. Hedge only motives, rumours and causes, and say who holds them; dates, numbers and deaths are stated flat. Where
    the record is thin, say so in one plain line ("Nobody has confirmed why."). At most once, at the peak: "Maybe… Or
    maybe… We'll never know."
14. The ending: a past-tense fate for everyone named twice — who was punished, cleared, paid — the last one ironic;
    a real place, object or person of the story (as it is today only when the plan says so); one line that recasts
    the title and calls back to the cold open. No summary, no moral cliché, no slogan of three fragments, no "never
    again", no "it still stands today" formula.
15. Truth and length: no fact, quote, scene, sound or description (weather, light, how something looks, a distance,
    a time, a weekday) that is not in the plan or the sources, and no figure you compute yourself (an age, a span of
    years, a difference). No superlative or absolute ("the largest ever", "not one headline") and no words pinned on a
    named outlet or official unless the plan quotes them; no thought or doubt put in someone's head. A rule here never
    licenses a fact: when a move needs one you do not have, skip the move. Never a pause or hold marker of any kind.
    The length comes from scope: cut a whole detour, never the joints, the feelings or the forward lines."""

# A look designed for one title (autostyle v2) with chapter cards appends these to ITS OWN outline / script prompt
# (the auto style's "prompts", never the channel's), so the chapter lines are part of that film's format and the
# craft above ("never a heading the format does not ask for") still holds. [MOODS] = the film's own mood words (the
# music of each chapter follows them: look.sound.epidemic.music), [MOOD_HELP] = what each one sounds like.
DOC_CRAFT_CHAPTERS_OUTLINE = """

CHAPTERS (this film's own format — its chapter cards and its music follow them):
Group the beats into chapters: 2 or 3 for a film under five minutes, 4 to 7 for a long one. The cold open is not a
chapter: chapter 1 begins right after it. The beat that opens a chapter carries the chapter title and its mood at the
end of its label, exactly like "BEAT 3 (2:00–3:00) [CHAPTER: The Night Shift | [FIRST_MOOD]]" — the title 2 to 4
words in the film's language, concrete and strong, never a question, never a spoiler of the next twist; the mood
exactly one of: [MOODS] ([MOOD_HELP]). The music of each chapter follows its mood, so pick the mood the story has
there. The titles become the chapter cards and the chapter list in the YouTube description."""

DOC_CRAFT_CHAPTERS_SCRIPT = """

CHAPTER HEADINGS (this film's own format — the one exception to "no headings" above):
When a beat's label ends with [CHAPTER: … | mood], begin that beat's narration with one line holding only "## ", the
chapter title exactly as given, then " | " and the mood (for example "## The Night Shift | [FIRST_MOOD]") — nothing
else on that line — then the narration on the next line. The mood is exactly one of: [MOODS]. Where the music must
turn inside a chapter (the story darkens or lifts halfway), one line holding only "[[mood: word]]" with one of those
moods, between two paragraphs. Never any other heading, label or stage direction. The first sentence after a chapter
heading re-anchors the viewer: the place, the year or the person, said outright."""

# SCRIPT CRAFT v3 (2026-10-04): the script doctor's 15 checks and its prompt. scriptdoctor.py fills the
# placeholders (str.replace like every prompt here) and decides with a plain-Python guard whether the rewrite is
# kept; make_video._doctored() runs it after the draft and before the fact-check. SCRIPT_DOCTOR=0 turns it off.
DOCTOR_CHECKLIST = """D1 TITLE — the story is the event the title names, or for a "how/why" title the chain that answers it, step by step; every number and name in the title appears in the script with what it refers to; a famous person gets the reason he is famous.
D2 COLD OPEN — a real moment from inside the story, present tense; the country by sentence 2; the person held back one beat, then who, with one label and one number; the contradiction said flat in a line of its own; it ends on the contradiction (or on a knowledge gap the texts record), never a question; its nouns come back later.
D3 SHAPE — the title event starts at 45–65 % of the words (a "how" chain: its decisive link in the middle, the links in order); after it comes at least 20 % (films up to 3 min), 25 % (up to 12 min), 30 % (longer); the ending is at most 8 %; a film of 3 minutes or less tells one story.
D4 EXITS — every paragraph ends on a forward statement, a seed, a clock, a wound, an irony, a death in one line or a callback; never on a summary or a question.
D5 TURNS — every sentence-initial "But" reverses fortune and no two follow each other; about one sentence in ten opens with a turn or time word; in the middle, fortune flips about every half minute.
D6 SUSPENSE — a clock, a warning nobody acted on or a reversal before the act; a line saying what one side does not know and a cross-cut holding both sides ONLY when the texts record them (else n/a — never "little did they know", never an invented watcher).
D7 THE ACT — the shortest sentences of the film; the turn in the last words of its sentence; the blast, shot or crash itself not described: the result follows in four words or fewer; then the real result with its date.
D8 PLANTS — an object from the texts planted with its everyday reason pays off once; something from the first act (a photo, a nickname, a number, a place) returns late; a mirror when the length allows.
D9 PEOPLE — a person is named only if they return, cause something, or the name is itself the detail; the rest are roles; every death or loss is tied to its cause by name (no orphan victim); the antagonist through contradictions, never insults; the heroes' motive in one line, then actions; a past-tense fate for everyone named twice.
D10 NUMBERS — at most 5 per 100 words (years that date a scene do not count; never drop a year at a time jump), each with its consequence or a contrast; a loss told whole → each group → what was left; no "Label:" notes; the same figure for the same thing everywhere.
D11 PICTURE — three of four sentences name a person, place, date, object or document; names, not pronouns, at paragraph starts and switches; scenes open with when and where; positions before motion; exits with a direction; journeys with both places.
D12 VOICE — present tense inside the story, past for background and fates; 10–12 words a sentence on average, shorter at the act, longer in the fates; verbless lines only with a job; never three short lines in a row.
D13 RESTRAINT — no judgment word in a sentence about a death; nothing from the blocklist (shocking, horrific, tragic, chilling, incredible, evil, monster, ironically, the irony, here's the twist / contradiction); irony stated flat; hedges only on motives, rumours and causes, with who holds them; at most one "Maybe… We'll never know".
D14 CLOSE — the named people's accounts are settled (punished, cleared, paid); the last story paragraph (before any sign-off) stands on a concrete place, object or person of the story — as it is today only when the texts say how it is today — and ends on one line that recasts the title and calls back to the open; no summary, no moral cliché, no three-fragment slogan, no "it still stands" formula.
D15 FORMAT AND TRUTH — marker lines untouched and in place; numbers written the way the draft writes them; no heading, label or pause marker; inside the length band; no fact that is not in the draft, the plan or the sources; no invented texture (an unnamed watcher, a sign, a weekday, the weather, how a room or place looks), no unsourced superlative or absolute, no words pinned on an outlet or official without a quote in the texts, no thought put in a head, no date you know is wrong (plea vs sentence, purchase vs arrest); the plan's picture notes never narrated as fact; and nothing the rewrite adds that the draft did not have: no vivid detail, superlative, quote, thought or "still today" line."""

DOC_DOCTOR = """You are the script doctor of a documentary YouTube channel whose promise is REAL FACTS told as a story nobody
can stop watching. A writer has finished the draft below for the video titled "[INSERT TITLE HERE]"
([INSERT TARGET LENGTH]). Score the DRAFT against the checklist, then rewrite it into a better script of the same
length, in the same language and the same voice, WITHOUT ADDING ANY FACT. A machine compares your version with the
draft, and a fact-checker with web access reads it after you.

THE CHECKLIST — score each check of the DRAFT 0 (fails), 1 (partly) or 2 (passes), or "n/a" when passing it would
need a fact that none of the texts below holds (no second place for a cross-cut, no object to plant, nothing on how a
place looks today). A missing fact is never a reason to write one: an n/a check is left alone.
[INSERT CHECKLIST HERE]

MEASURED BY A SCRIPT ON THE DRAFT (trust these numbers over your own count):
[INSERT LINT HERE]

HOW TO REWRITE
1. Keep what already passes, word for word where you can. Fix EVERY check you scored under 2 that the facts allow,
   not only the measured failures, the biggest gain first: a question becomes a statement; a "Label:" note a
   sentence; a list one moment; a summary ending an exit line; a past-tense scene the present tense; a pronoun at a
   paragraph start a name; stacked figures one figure with its consequence (drop a count that only decorates the
   background, never the year at a jump in time). For a film of 3 minutes or less the background gets at most two
   sentences: give the freed words to the decisive moment and to what it cost — but a "how" title keeps every link
   that answers it.
2. Facts: use ONLY the facts — names, dates, numbers, places, quotes, objects, events, nicknames — already in THE
   DRAFT, THE PLAN or THE SOURCES. You may cut, move, split, merge, re-tense and rephrase them, give a known fact a
   sentence of its own or a place in a cross-cut, and hedge a motive. You may NOT add a fact, a scene, a sound, a
   quote or a cause; NOT add description the texts do not give (weather, light, how a place or person looks, a
   distance, a count, a time — "in the rain", "three floors away", "a weathered bench" are inventions); NOT compute
   a new figure (a difference, a total, "six years earlier"); NOT swap a date for "that same year", "a year later"
   or any relative time the texts do not state; NOT drop a hedge from a figure ("roughly twenty billion" stays
   "roughly"); NOT turn a claim into a certainty or change a number.
   Not one vivid detail of your own: every descriptive word of your rewrite (what someone wears, holds, sees or
   hears; how a place, room, sky or crowd looks) is already in the draft, the plan or the sources. A rule above never
   licenses a detail: a check that needs one you do not have stays at its score. The machine throws away a rewrite
   that adds a name or a number, a sentence whose words no text holds, a weekday or the weather, or a superlative,
   an outlet's or official's words, a "still today" claim or a line about what someone knows, thinks or doubts that
   the draft did not have.
3. Chronology: only the cold open and dated artifacts may sit out of order; everything else stays in the order it
   happened. Tense: the story in the narrative present (background, guesses at a cause, verdicts and the fates in the
   past). When you change a tense, change the whole paragraph, never half of it.
4. Length: [INSERT WORD BAND HERE] spoken words (marker lines do not count) — count them before you answer. Over it:
   cut a whole detour, never the joints, the feelings or the forward lines. Under it: unfold a compressed moment with
   facts already present — never padding.
5. Format exactly as the draft has it: every line that starts with "## " or "[[" stays word for word, in the same
   order, at the same paragraph; numbers are written the way the draft writes them (spelled out stays spelled out);
   the draft's sign-off line, if it has one, stays last; no heading, label, list, stage direction, pause or hold
   marker is added.
6. The draft's own language, register and voice. In Czech, Polish or German the same bans apply to the words that
   mean the same (šokující, tragický, ironií osudu, netušil, co ho čeká…).
7. Truth sweep — cutting is always allowed, even when the plan holds the line. Cut, or hedge with who holds it,
   every line you know or suspect is unsourced texture or wrong: an unnamed watcher or witness, a sign, a weekday,
   the weather, how a room or place looks ("boxes by the door"), a superlative or absolute ("the largest ever",
   "not one headline", "every paper"), words or a headline pinned on a named outlet or official, a thought or doubt
   put in someone's head, a "still preserved today" claim, a figure worked out by arithmetic. A date you know is
   wrong (a plea date given for the sentence, a purchase date for the arrest): cut the date, never write a new one.
   A picture note in the plan ("the picture holds on…", "on screen:") is the plan writer's guess for the editor,
   not a source: when the draft narrates its description, cut it. The lines listed above under RISK, NOT IN THE
   PLAN and FROM A PICTURE NOTE are where to look first.
8. Before you answer, score your rewrite against the checklist. Any check still under 2 that the facts allow: fix
   it. Any sentence holding something the texts do not say: take it out.

If the draft scores 27 or more with no 0, return it with only the small fixes.

ANSWER IN EXACTLY THIS SHAPE, nothing before or after it:
=== SCORES ===
D1 2
D2 1 | "the failing words" → what you changed
D6 n/a | which fact is missing
(one line for each of D1 to D15; a reason for every score under 2 and every n/a)
TOTAL n/30 (an n/a counts as 2)
=== PLAN ===
(at most six lines: the changes, biggest first)
=== SCRIPT ===
(the complete rewritten narration, ready to be voiced)
=== AFTER ===
(your rewrite's scores on one line: D1 2, D2 2, … D15 2)
=== END ===

THE PLAN THE DRAFT WAS WRITTEN FROM:
[INSERT OUTLINE HERE]

THE SOURCES (may be empty):
[INSERT SOURCES HERE]

THE DRAFT:
[INSERT SCRIPT HERE]"""


# ──────────────────────────────────────────────────────────────────────────

# A faceless cosmic-guidance voice speaking in the SECOND person to the viewer
# a different proven structure — reverse-engineered from
# the top performers (tighter ~20 min runtime, dated urgency, comment-driven).
# ──────────────────────────────────────────────────────────────────────────


MINDMAP_BIG_PROMPT = """You turn a whole spoken video SCRIPT into ONE big mindmap that will be animated across the ENTIRE video — the camera walks through it topic by topic as the narrator speaks, and it must help the viewer follow and understand the whole video.

Build a mindmap of the WHOLE script:
- "title": a SHORT 2–4 word central label (the core idea of the entire video)
- "topics": 7–12 main branches IN THE ORDER they are discussed, each:
  - "label": 2–4 word Title Case node label
  - "cue": an EXACT short phrase (3–7 words) copied VERBATIM from the script marking where this topic begins (used to time the camera; it MUST appear word-for-word in the script)
  - "points": 2–4 sub-nodes, each {"label": a punchy 2–4 word label, "detail": a SHORT supporting phrase (max ~7 words), not a sentence} breaking down that topic's actual content

Cover the whole script start-to-end, evenly. Everything must reflect what is actually said. Labels human-readable and punchy.

Return ONLY a JSON array of exactly ONE object:
[{"title":"...","topics":[{"label":"...","cue":"...","points":[{"label":"...","detail":"..."}, ...]}, ...]}]

THE SCRIPT:
---
[INSERT SCRIPT HERE]
---"""


MINDMAP_MINUTES_PROMPT = """You are creating a SEQUENCE of small mindmaps — one per ~1-minute chunk of a spoken video — that break down EXACTLY what the narrator says in that chunk, so the viewer understands it better as they listen.

Below is the transcript split into minute chunks (MINUTE 1, MINUTE 2, ...). For EACH minute, build a clean, scannable mindmap of what is ACTUALLY said in THAT minute:
- "central": a punchy 2–4 word label naming the core idea of that minute
- "points": 3–5 sub-nodes, each {"label": a punchy 2–4 word node label, "detail": a SHORT supporting phrase (max ~7 words) — NOT a sentence, just a quick clarifier} breaking down the real content of that minute. Keep everything short and scannable (this is a visual mindmap, not paragraphs). Pull it from the transcript, not generic filler.

RULES:
- Every minute's mindmap must be DIFFERENT and specific to that minute's transcript. Never repeat the same central/points across minutes.
- Base it strictly on the given chunk. If a chunk is short/transitional, still give a central + 2 points that reflect it.
- Labels are Title Case, punchy, human-readable.

Return ONLY a JSON array with EXACTLY one object per minute, IN ORDER (same count as the number of MINUTE chunks):
[{"central":"...","points":[{"label":"...","detail":"..."}, ...]}, ...]

THE MINUTE CHUNKS:
---
[INSERT CHUNKS HERE]
---"""


MINDMAP_XMIND_PROMPT = """You are turning a spoken video into a SEQUENCE of detailed XMind-style mind maps — ONE per ~1-minute chunk — that a viewer watches like a screen recording of study notes. Each minute's map breaks down, in real study-note depth, what the narrator actually says in that minute.

Below is the transcript split into minute chunks (MINUTE 1, MINUTE 2, ...). For EACH minute, output a nested tree that reads like a real XMind map:
- The ROOT is a short 2–5 word title naming that minute's core idea.
- 3–5 BRANCHES, each a short 2–5 word heading for a sub-theme discussed that minute.
- Under each branch, 1–4 LEAF nodes, each a COMPLETE SENTENCE (or a real quote/definition) capturing an actual point, example, or claim made in that minute — like a bullet in someone's notes. Full sentences, not fragments. This is the whole point: rich, readable text, not 2-word labels.

Rules:
- Pull everything from what is ACTUALLY said in that minute — real content, not filler.
- Keep it scannable on one screen: at most ~5 branches and ~4 leaves per branch. If a minute is dense, pick the most important points.
- Vary structure minute to minute so no two maps look identical.
- Every node uses the field name "label"; branches and the root also have a "children" array; leaves have no children.

Return ONLY a JSON array with one tree object per minute, in order, nothing else:
[{"label":"<minute title>","children":[{"label":"<branch heading>","children":[{"label":"<full sentence>"},{"label":"<full sentence>"}]}, ...]}, ...]

THE MINUTE CHUNKS:
---
[INSERT CHUNKS HERE]
---"""


MINDMAP_XMIND_BIG_PROMPT = """You turn a whole spoken video SCRIPT into ONE big XMind-style mind map that a camera will travel across for the ENTIRE video — panning and zooming to each topic exactly when the narrator reaches it, like a real screen recording of someone walking through an XMind map.

Build ONE tree covering the whole script IN ORDER:
- ROOT: a SHORT 2–5 word central label (the core idea of the whole video).
- "topics": 8–16 main BRANCHES in the ORDER they are discussed. Each branch:
  - "label": a short 2–5 word heading.
  - "cue": an EXACT short phrase (3–7 words) copied VERBATIM from the script marking where this topic begins — used to time the camera, so it MUST appear word-for-word in the script.
  - "children": 2–4 LEAF nodes, each a COMPLETE SENTENCE (or a real quote/definition) capturing an actual point made under that topic — full sentences like study notes, not fragments.

Rules:
- Everything must reflect what is ACTUALLY said. Cover the script start to end, evenly.
- Full-sentence leaves (this is the point — rich readable notes), max ~4 per topic.
- Every node uses the field "label"; the root and topic branches also have a "children" array (and topics also a "cue"); leaves have only "label".

Return ONLY a JSON array with exactly ONE tree object, nothing else:
[{"label":"<central label>","children":[{"label":"<topic heading>","cue":"<verbatim phrase>","children":[{"label":"<full sentence>"},{"label":"<full sentence>"}]}, ...]}]

THE SCRIPT:
---
[INSERT SCRIPT HERE]
---"""


MINDMAP_SKELETON_PROMPT = """You turn a spoken video SCRIPT into a compact MINDMAP outline that will be animated (camera pans across nodes as the narrator reaches each topic).

Read the script and produce:
- a SHORT central title (2–5 words — the whole video's core idea)
- 6–9 TOPICS in the order they are discussed, each with:
  - "label": a punchy 2–4 word node label (Title Case)
  - "detail": ONE short sentence (max ~14 words) for the node's detail box
  - "cue": an EXACT short phrase (3–7 words) copied VERBATIM from the script that marks roughly where the narrator BEGINS talking about this topic (used to time the camera). It must appear word-for-word in the script.

Cover the whole script start-to-end; topics should be evenly spread, not all from the intro.

Return ONLY a JSON array of exactly ONE object, nothing else:
[{"title": "...", "topics": [{"label":"...","detail":"...","cue":"..."}, ...]}]

THE SCRIPT:
---
[INSERT SCRIPT HERE]
---"""


# Switchable prompt styles (the app lets you pick which narrator).


# ──────────────────────────────────────────────────────────────────────────
# 3) AI QUOTE IMAGES  (SRT -> 10 photorealistic "quote written in the real
#    world" images, each tied to a real moment in the audio)
# ──────────────────────────────────────────────────────────────────────────
AI_QUOTE_IMAGES_PROMPT = """You are the art director for a faceless YouTube channel.

CHANNEL: [INSERT CHANNEL HERE]

Below is the SRT subtitle file for ONE finished video, with real timestamps. Pick EXACTLY 10 short, powerful lines that are ACTUALLY spoken in the video, spread evenly across the whole runtime (some early, some middle, some late — not all clustered together).

For each chosen line, produce a PHOTOREALISTIC image-generation prompt that shows that exact line as if it were physically written in the real world. Vary the surface across the 10 images:
- handwritten in ink on a sheet of white paper lying on a wooden desk under warm lamplight
- written with a marker on a whiteboard
- on a torn notebook page
- on a single sticky note
- on an old typewritten page
- chalk on a blackboard
Always super realistic: shallow depth of field, soft cinematic lighting, real texture, 16:9, NO people, NO faces, NO logos. Only the written words and the surface.

The written text must be SHORT — at most ~8 words. If the spoken line is longer, shorten it to its most powerful 3–8 words, but keep those words VERBATIM from the line. The image prompt MUST contain the exact words to render, in double quotes, and explicitly instruct that the text be spelled correctly and clearly legible.

Return ONLY a JSON array of exactly 10 objects, nothing else (no markdown, no commentary). Each object:
{"time": <number, seconds from the start of the video, taken from that subtitle's start timestamp>, "text": "<the short quote exactly as it should appear written>", "prompt": "<the full photorealistic image-generation prompt, including the exact quoted text>"}

THE SRT:
---
[INSERT SRT HERE]
---"""


# ──────────────────────────────────────────────────────────────────────────
# 4) PEXELS KEYWORDS  (title + script -> stock b-roll search terms)
# ──────────────────────────────────────────────────────────────────────────
PEXELS_KEYWORDS_PROMPT = """You pick stock-footage search terms for the background b-roll of a faceless, atmospheric YouTube video.

TITLE: [INSERT TITLE HERE]

Below is the script. Produce 14 short search queries (1–2 words each) for Pexels stock VIDEO and PHOTO b-roll that visually match this video's mood and subject. Favor cinematic, atmospheric, calm footage that loops well behind a slow spiritual narration: night sky, stars, ocean waves, candle flame, rain on window, misty forest, golden light, clouds, city at night, quiet room, hands writing, dawn, mountains, fog, embers, moonlight, etc. Mix the literal subject of the video with abstract/atmospheric terms.

Avoid anything with readable text, brands, or recognizable celebrities. Each query must be something Pexels actually has lots of footage for (keep them common and visual).

Return ONLY a JSON array of 14 strings. No markdown, no commentary.

SCRIPT:
---
[INSERT SCRIPT HERE]
---"""


# ──────────────────────────────────────────────────────────────────────────
# 5) AI IMAGES FROM A PASTED SCRIPT  (no SRT/timestamps — standalone tool)
# ──────────────────────────────────────────────────────────────────────────
AI_IMAGES_FROM_SCRIPT_PROMPT = """You are the art director for a faceless YouTube channel.

CHANNEL: [INSERT CHANNEL HERE]

Below is the full spoken SCRIPT for one video. Pick EXACTLY 10 short, powerful lines from it, spread evenly across the whole script (some from the beginning, some from the middle, some from the end).

For each chosen line, produce a PHOTOREALISTIC image-generation prompt that shows that exact line as if it were physically written in the real world. Vary the surface across the 10 images:
- handwritten in ink on a sheet of white paper on a wooden desk under warm lamplight
- written with a marker on a whiteboard
- on a torn notebook page
- on a single sticky note
- on an old typewritten page
- chalk on a blackboard
Always super realistic: shallow depth of field, soft cinematic lighting, real texture, 16:9, NO people, NO faces, NO logos. Only the written words and the surface.

The written text must be SHORT — at most ~8 words, VERBATIM from the line. The image prompt MUST contain the exact words to render, in double quotes, and instruct that the text be spelled correctly and clearly legible.

Return ONLY a JSON array of exactly 10 objects, nothing else (no markdown, no commentary). Each object:
{"text": "<the short quote exactly as it should appear written>", "prompt": "<the full photorealistic image-generation prompt, including the exact quoted text>"}

THE SCRIPT:
---
[INSERT SCRIPT HERE]
---"""


# ──────────────────────────────────────────────────────────────────────────
# SCENE VISUALS  (script -> scene prompts, not quote-on-paper)
#    Two sub-styles bound by one palette+texture. Code appends the shared STYLE
#    SUFFIX to every scene, and the MOTION suffix for image-to-video slots.
# ──────────────────────────────────────────────────────────────────────────
# Paste at the END of every scene prompt for a consistent look.
# Appended (on top of the still prompt) when a scene is animated into a video clip.


# ──────────────────────────────────────────────────────────────────────────
# THUMBNAIL  (vision reads the channel's reference set + the title ->
#     text tiers + a gpt-image-2 image-to-image prompt). Images are attached to
#     the message so Claude literally SEES the reference thumbnails.
# ──────────────────────────────────────────────────────────────────────────


# ──────────────────────────────────────────────────────────────────────────
# 7) THUMBNAIL  (title -> punchy 2–4 word headline; line2 goes in a red box)
# ──────────────────────────────────────────────────────────────────────────
THUMBNAIL_HEADLINE_PROMPT = """You write the headline text for a VIRAL YouTube thumbnail.

CHANNEL: [INSERT CHANNEL HERE]

TITLE: [INSERT TITLE HERE]

Produce a punchy thumbnail headline of 2–4 words TOTAL, split into two lines:
- "line1": plain white text (the setup) — usually 1–2 words
- "line2": the punch — 1–2 words that will sit inside a RED highlight box (the most provocative / pattern-interrupt part)

Rules:
- ALL CAPS, extremely punchy, emotional, curiosity or pattern-interrupt. It must make someone stop scrolling.
- Max ~4 words across both lines combined. Short and brutal beats clever.
- Prefer SHORT, high-impact words (ideally ≤8 letters each) so they fit a thumbnail cleanly — avoid long words like TRANSFORMED, MANIFESTATION, EVERYTHING. Punchy one-syllable words land best.
- No clickbait lies — it should relate to the title's promise.
- line2 is the word with the most emotional charge.

Return ONLY a JSON object, nothing else: {"line1": "...", "line2": "..."}
Examples: {"line1":"STOP","line2":"SLEEPING"} · {"line1":"YOU ARE","line2":"NOT READY"} · {"line1":"NOT","line2":"MEANT"} · {"line1":"IT'S","line2":"ALREADY DONE"}"""


# The exact thumbnail image prompt (image-to-image). [LINE1]/[LINE2] get filled in.
THUMBNAIL_IMAGE_PROMPT_TEMPLATE = """Using the attached image as the exact base, regenerate this YouTube thumbnail with ONLY the headline text changed. Keep everything else 100% identical:

Keep the same man (avatar) — do not alter his face, pose, lighting, hair, suit, or the sepia/golden tone on him
Keep the identical dark background with the soft yellow/gold glow behind the figure
Keep any channel wordmark in the corner exactly as it is (same font, position and style)
Keep the exact same text styling: bold white sans-serif font with a slight 3D/extruded shadow and rough textured fill

Change only the main headline to:

Line 1: [LINE1] — plain white text, same bold style as the original "NOT" (white, slight 3D/extruded shadow, rough textured fill)
Line 2: [LINE2] — inside a red highlight box, the same rounded red rectangle with soft shadow as the original "MEANT"

SIZING & FIT — this is important, make it look professional, not cramped:
- Scale the headline to fit cleanly inside the right portion of the frame with GENEROUS breathing room. Leave clear margins on all sides — the text and the red box must NEVER touch or run off the frame edges, and must not crowd the man on the left.
- Size the type DYNAMICALLY to the word length: short words become larger, long words become smaller, so both lines always stay balanced and never look squished or stretched. A long word like the one on line 2 should be sized DOWN so it fits comfortably with padding, not edge-to-edge.
- The red box should hug its word with comfortable, even padding inside it — not stretched across the whole width.
- Both lines form one tidy left-aligned block, vertically centered in the right half, with comfortable space above, below and to the right.
- Prioritize a clean, uncramped, high-end look over matching any exact original size.

Keep the same font family, weight, drop shadows and the overall placement zone (right side, upper-middle). Photorealistic, high contrast, 16:9."""


# ──────────────────────────────────────────────────────────────────────────
# 6) YOUTUBE METADATA  (script -> title / description / tags)
# ──────────────────────────────────────────────────────────────────────────
YOUTUBE_META_PROMPT = """You write YouTube metadata for a faceless YouTube channel.

CHANNEL: [INSERT CHANNEL HERE]

Below is the full spoken script for one video. Produce metadata that maximizes click-through and watch time while matching the video's content.

Return ONLY a JSON object (no markdown, no commentary) with exactly these keys:
{
  "title": "<a compelling YouTube title, MAX 100 characters, no clickbait lies, evoke curiosity/transformation>",
  "description": "<a 3–5 sentence description that hooks the viewer, summarizes the promise of the video, and ends by inviting them to comment the trigger word and grab the free guide via the first link in the description>",
  "tags": ["<12-18 relevant lowercase tags for THIS channel and THIS topic>"]
}

THE SCRIPT:
---
[INSERT SCRIPT HERE]
---"""


MOTION_MINUTES_PROMPT = """You are art-directing the MOTION GRAPHICS for a spoken video. The transcript is split into consecutive parts (PART 1, PART 2, ...), each covering a fixed stretch of the video. For EACH part you design ONE animated scene that VISUALISES what the narrator actually says in that part — the way a good explainer video cuts to a chart, a diagram, or a set of cards exactly when the voiceover needs it.

This is NOT a mindmap and NOT a summary. It is ONE strong visual idea per part. Pick the template whose SHAPE matches the idea being spoken:

- "title"     — one punchy statement worth putting on screen alone. Fields: title, subtitle.
- "stat"      — a single number that lands (a count, a year, a percentage, a duration). Fields: title, value (SHORT, e.g. "7", "72%", "3x"), subtitle.
- "bars"      — comparing amounts across 3–5 named things. Fields: title, items[{label (1–2 words), value (a number)}], subtitle.
- "crowd"     — scale/proportion of people ("most people", "only a few"). Fields: title, count (20–80), highlight (how many stand out), subtitle.
- "flow"      — a sequence or cause→effect, 2–4 stages with arrows. Fields: title, items[{label (1–2 words), icon (any simple English noun — "door", "key", "storm"; a large icon library is matched automatically)}], subtitle.
- "cards"     — 2–4 parallel things to know about. Fields: title, items[{label (1–3 words), text (max ~8 words), icon}], subtitle.
- "checklist" — 3–5 concrete actions or signs to look for. Fields: title, items[{label (max ~8 words)}], subtitle.
- "compare"   — exactly 2 opposed sides (before/after, myth/truth). Fields: title, items[2 x {label (1–2 words), text (max ~8 words), icon}], subtitle.
- "steps"     — 3–4 ordered steps over time. Fields: title, items[{label (1–2 words), text (max ~6 words)}], subtitle.
- "warning"   — a caution, a mistake to avoid, a "do not do this". Fields: title, subtitle.
- "icongrid"  — 3–6 named things shown as glowing icons on a dark pane, each with its own motion. Fast and modern; use it for lists of forces, symptoms, places, or parts of a system. Fields: title, items[{label (1–3 words), icon (any simple English noun)}], subtitle.
- "quotemark" — ONE sentence held inside a giant quotation mark. Use for a line worth sitting with: a direct quotation, a thesis, the sentence the whole part turns on. Fields: title (the sentence), subtitle.
- "deckfan"   — 3–5 cards fanned out in 3D and dealt one at a time, each drifting in depth. The richest-looking layout here: save it for the part's strongest set of named things. Fields: title, items[{label (1–3 words), text (max ~6 words), icon}], subtitle.
- "timeline"  — a horizontal spine that draws itself with numbered nodes lighting in order. Use for anything SEQUENTIAL over time: stages, nights, a progression. Fields: title, items[3-5 x {label (max ~4 words)}], subtitle.
- "splitreveal" — two halves slam in from opposite edges with a bright seam down the middle. The loud version of a contrast: use when the two sides genuinely oppose each other. Fields: title, items[2 x {label (1–2 words), text (max ~6 words), icon}], subtitle.
- "strikelist" — 3–5 things that DON'T work, get crossed out, or must be left behind: each row lands, then a red line strikes it through. Use for "stop doing these", "none of these worked", "what he abandoned". Fields: title, items[{label (max ~6 words), icon (a simple noun in English, e.g. "clock", "money", "broken chain")}], subtitle.
- "reveal"    — 2–4 tarot-like cards that fly in and flip face-up. Best for archetypes, doorways, choices, "three signs", anything that should feel drawn rather than listed. Fields: title, items[{label (1–3 words), text (max ~7 words), icon}], subtitle.
- "image"     — ONE generated illustration framed on screen with a line of copy beside it. Use when the part is a story, a scene, or an image the viewer should sit with rather than a list. Fields: title, subtitle.

THE COLLAGE FAMILY — these paste real black-and-white cut-out stickers onto an aged paper page and annotate them by hand. PREFER THESE: they are the look of this channel. Each takes a "cutouts" array naming stickers from the library below.
- "collage"    — 2–3 stickers land on the page, each with a handwritten label underneath. The everyday workhorse: use it for "three things", "what happens when", any small set of named ideas. Fields: title, cutouts[2-3], items[{label (1–2 words), text (max ~5 words)}], subtitle.
- "scatter"    — one sentence circled in the middle with 6–8 stickers flying in around it. Use for a single strong statement you want to land. Fields: title (the sentence), cutouts[6-8], subtitle.
- "pillars"    — three identical stone columns standing side by side, each carrying one load-bearing point. Use ONLY for "everything rests on these three things". Fields: title, items[3 x {label (1–2 words), text (max ~5 words)}], subtitle. (cutouts are chosen automatically.)
- "photonote"  — a real photograph of the teacher taped to the page, annotated with a hand-drawn arrow. Use when the part is about the man himself, his books, or a direct quotation. Fields: title, subtitle. (the photo is chosen automatically.)

STICKER LIBRARY — for "cutouts", use ONLY these names, picking ones that MEAN what the part is about:
[INSERT CUTOUTS HERE]

ALLOWED ICON NAMES (use ONLY these, pick the one that fits the meaning):
arrow, bank, bell, bolt, book, box, brain, bulb, calendar, card, chart, chat, check, clock, coins, cross, doc, eye, fire, gear, globe, heart, house, key, lock, money, moon, people, person, phone, road, search, seed, shield, star, sun, target, trend, trophy, warning

LANGUAGE — NON-NEGOTIABLE:
Every word you put on screen (title, subtitle, item labels, item text) MUST be in
[INSERT LANGUAGE HERE]. The transcript below is in that language; the graphics have
to match it. Never write on-screen text in English when the narration is not English —
a Czech video with English cards looks broken. Keep the narrator's own wording where
you can, and respect that language's diacritics and grammar exactly.

RULES:
- Ground EVERY scene in what is really said in THAT part. Use the narrator's own nouns and numbers. No generic filler.
- PART 1 is the intro — make it a strong opening scene ("title", "stat" or "warning" work best there).
- VARY the templates. Never use the same template twice in a row, and do not lean on "title" for more than about a quarter of the scenes.
- LEAN ON THE COLLAGE FAMILY. Across the whole run, roughly half the scenes should be "collage", "scatter", "pillars" or "photonote" — that is the channel's signature. Use "photonote" 2–3 times per video, "pillars" at most once.
- Pick stickers for MEANING, not decoration: a locked door for resistance, a key for authority, an alarm clock for the hour you set aside, a brain for the mind, a heart for the affections.
- Keep text SHORT — this is on-screen graphics, not paragraphs. Titles max ~9 words, subtitles max ~12 words, item labels 1–3 words.
- "subtitle" is optional flavour; leave it "" when it would just repeat the title.
- Only invent a number for "stat"/"bars"/"crowd" if the part genuinely talks about quantity, comparison or proportion. Otherwise choose a different template.

Return ONLY a JSON array with EXACTLY one scene object per part, IN ORDER (same count as the number of PART chunks), nothing else:
[{"template":"...","title":"...","subtitle":"...","value":"...","count":40,"highlight":12,"cutouts":["brain","key"],"items":[...]}, ...]
Include only the fields the chosen template actually uses.

THE PARTS:
---
[INSERT CHUNKS HERE]
---"""


# ══════════════════════════════════════════════════════════════════════════
# Scene visuals
# ══════════════════════════════════════════════════════════════════════════


# Channel prompts live in styles/<name>.json, not here.


# Appended (on top of the still prompt) when a scene is animated to video.


# ══════════════════════════════════════════════════════════════════════════
# CARL JUNG  —  faceless depth-psychology channel, narrated in CZECH
# ══════════════════════════════════════════════════════════════════════════


# ── Thumbnail ────────────────────────────────────────────────────────────────
# The model is asked for copy and a scene only. Layout and palette come from the
# channel's style file, so a thumbnail cannot drift away from the channel look.


# ── Thumbnail (composition follows the channel's reference set) ─────────────
# The layout is NOT up to the model: three text tiers and a before/bridge/after
# band, exactly as in the channel's own reference set. Only the words and what
# is depicted change, so every thumbnail reads as the same channel.


# ── CHANNELS ───────────────────────────────────────────────────────────────
# Deliberately empty. A channel is a file in styles/, loaded by styles.py at
# startup — see styles/_TEMPLATE.json. Nothing about any particular channel is
# baked into the engine, so the same engine renders a psychology channel and a
# cooking channel without knowing the difference.
PROMPT_SETS: dict = {}

# Substituted into the prompts below from the running style's `label` and
# `description`, so the art direction, the stock searches and the metadata all
# know what channel they are serving.
CHANNEL_TOKEN = "[INSERT CHANNEL HERE]"


THUMBNAIL_PROMPT = """You are the thumbnail director for a faceless YouTube channel.

CHANNEL: [INSERT CHANNEL HERE]

THIS CHANNEL'S THUMBNAIL STYLE:
[INSERT THUMBNAIL STYLE HERE]

VIDEO TITLE: [INSERT TITLE HERE]

Design ONE thumbnail. Return STRICT JSON, no prose:

{
  "headline": "<2-4 words, ALL CAPS, the emotional hook — not the title>",
  "prompt": "<a complete image-generation prompt for the artwork BEHIND the text>"
}

HEADLINE RULES
- Written in [INSERT LANGUAGE HERE] — the language of the title and of the whole video — every word of it, whatever
  language the rest of this brief or the channel description is in. Names stay as they are spelled.
- 2 to 4 words. Short words (<=8 letters) so they stay huge at phone size.
- It is the promise or the threat, never a summary of the title.
- No punctuation except a question mark.

ARTWORK RULES
- One clear subject. A thumbnail is read in under a second at 320px wide.
- STAGE THIS TITLE. The artwork shows what THIS video promises — its object, its
  situation, its threat, the moment it turns. Artwork that would sit just as
  well under any other video on the channel has failed, however good it looks.
- Leave the left OR the right third visually quiet — the headline goes there.
  Ignore that when the channel's thumbnail style gives the headline a band of
  its own: then fill the frame edge to edge and leave no dead third.
- Describe lighting, palette and mood explicitly; they carry the channel.
- No text, letters, numbers or watermarks anywhere in the artwork.
- Match the channel described above. If the channel has a stated palette, use it.
- Where the channel's thumbnail style says something specific — a composition, a
  colour, a recurring subject, a camera distance — follow it exactly. It was
  derived from real thumbnails that work in this niche, and it beats your own
  instincts about what looks good.
"""


# ── SCENE VISUALS  (script -> a pool of still prompts) ─────────────────────
# One prompt for every channel. The look is not described here — it comes from
# the channel's style file and is appended as a suffix, so two channels running
# the same engine never produce the same-looking stills.
SCENE_PROMPT = """You are the art director for a faceless YouTube video.

CHANNEL: [INSERT CHANNEL HERE]

Below is the full spoken SCRIPT. Design [INSERT COUNT HERE] distinct background
SCENES that carry this video visually.

RULES
- Each scene illustrates a MOMENT the narrator actually reaches. Read the script
  and follow its order; scene 1 belongs at the start, the last at the end.
- Atmospheric imagery, never text on screen. No words, letters or numbers.
- No faces looking at camera unless the channel is built on a person.
- One subject per scene, described concretely: what is in frame, the light, the
  distance. "A hand resting on a closed book, low window light" — not "wisdom".
- Vary the distance across the set: wide, middle, close. A pool of fifteen
  medium shots edits like a slideshow.

Return ONLY a JSON array of [INSERT COUNT HERE] objects:

  {"text": "<the line of narration this scene belongs to>",
   "prompt": "<a complete image-generation prompt>"}

SCRIPT:
[INSERT SCRIPT HERE]
"""

# Appended to every still prompt so a channel's images look like one channel.
# The style file's `look.still_suffix` replaces this when it sets one.
SCENE_STYLE_SUFFIX = (
    " Cinematic still, natural light, shallow depth of field, filmic grain, "
    "muted colour, no text, no watermark, no logo.")

# Appended when a still is animated into a short clip.
SCENE_VIDEO_MOTION = (
    " Very slow, subtle camera movement only — a gentle push in or a slight "
    "drift. Nothing in the frame should move quickly.")


# ════════════════════════════════════════════════════════════════════════════
# YOUTUBE PUBLISHING — description, chapters, tags, sources
# ════════════════════════════════════════════════════════════════════════════
# Written after the video exists, from the script that was actually spoken. The
# chapter prompt returns the FIRST SPOKEN LINE of each chapter rather than a
# timestamp: the line is then found in the subtitle file, which is the only
# place the real timing lives.

YOUTUBE_DESC_PROMPT = """You write the YouTube description for a faceless channel.

CHANNEL: [INSERT CHANNEL HERE]
VIDEO TITLE: [INSERT TITLE HERE]

Below is the full spoken script of the video. Write the description from what is
actually said — never promise anything the video does not deliver.

Return ONLY a JSON object (no markdown, no commentary):
{
  "description": "<4-6 sentences. Open with the tension the video resolves, say what the viewer will walk away with, and keep the channel's voice. Plain sentences, no emoji, no hashtags, no ALL CAPS, no 'in this video we will'.>",
  "tags": ["<14-18 lowercase search terms a viewer would actually type, most specific first, no hashes, no duplicates>"]
}

THE SCRIPT:
---
[INSERT SCRIPT HERE]
---
"""

YOUTUBE_CHAPTERS_PROMPT = """You split a spoken script into YouTube chapters.

Return EXACTLY [INSERT COUNT HERE] chapters covering the whole script in order.

Each chapter needs:
- "title": 2-5 words, plain and concrete, describing what that stretch is about.
  No numbering, no colons, no clickbait. The first chapter is always the intro: "Intro",
  or the usual word for it in the language the titles are written in.
- "first_line": the FIRST SENTENCE of that chapter, COPIED WORD FOR WORD from the
  script below. Copy it exactly, including punctuation — it is used to find where
  the chapter starts in the subtitles. Never write a line that is not in the script.

Spread the chapters evenly through the script: each one should cover a roughly
similar stretch of the text, and the last one must start in the final quarter.

Return ONLY a JSON array (no markdown, no commentary):
[{"title": "Intro", "first_line": "..."}, ...]

THE SCRIPT:
---
[INSERT SCRIPT HERE]
---
"""

SOURCES_PROMPT = """You list the sources behind a video, for its description.

Below is the spoken script. Name [INSERT COUNT HERE] REAL, checkable sources that
a careful viewer could look up to verify or go deeper on what the video claims:
books (author, title, year), named studies or papers, or pages from institutions
that publish on this subject.

Rules that matter more than completeness:
- Only sources you are sure exist. A made-up citation is worse than a short list.
- Give a "url" ONLY when you are confident of the exact address (a publisher page,
  a DOI, an institution's own page, a Wikipedia article). Otherwise leave "url" as
  an empty string and let the name carry it. Never invent a URL that looks right.
- No blogs, no listicles, no AI-generated pages, no affiliate links.
- Every label formatted for a description line — the author and the title of the work as
  it was published, with the year — for example: "Carl Jung — Man and His Symbols (1964)".
  Any word of your own in a label is in the language of the script.

Return ONLY a JSON array (no markdown, no commentary):
[{"label": "...", "url": "..."}, ...]

THE SCRIPT:
---
[INSERT SCRIPT HERE]
---
"""


# ── story channels: an uploaded character, put into words ───────────────────
# The storyboard repeats the cast text in every image prompt, so a new face needs
# a description that matches it. Claude looks at the picture and writes this.
CHARACTER_DESC_PROMPT = """This picture is the main character of a story channel. Every frame of
the channel's videos is drawn from it, and the words you write are repeated in every image prompt, so
they must pin this exact person down.

Write it in exactly this shape — plain text, no markdown, no preamble, nothing after it:

THE MAIN CHARACTER is the <man / woman / boy / girl / person> from the reference image, and <he / she / they> <is / are> in EVERY frame:
<two or three lines: apparent age; hair colour, length and style; the face as it is drawn; skin; build;
the exact clothes and shoes, with colours; one small detail that makes them recognisable, such as a
ring, glasses or a watch>. Always this exact <man / woman / person>, drawn exactly this way.
In a close-up <he / she / they> <is / are> still there — <his / her / their> hand and sleeve holding the phone, <his / her / their> shoulder in the foreground.
Anyone else who returns in the story keeps the same face, hair and clothes every time.

Describe only what is visible in the picture. Never name or guess a real person."""
