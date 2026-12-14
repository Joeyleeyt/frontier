"""storyshape — engine v6 STORY module (bible: ~/frontier_refs/bibles/STORYTELLING.md §18-§26, INTROS.md §3).

1. Ten story SHAPES with beat templates (§26) and a shape picker per title (§18, §30 #2).
2. The plan parser for the v4 outline (SHAPE / HOOK ENGINE / PROMISE / LOOPS / PAYOFFS / MOTIF / BOOKEND ... + per-beat
   TAGS and EVIDENCE, §27c).
3. Beat tags (§25) on the finished narration -> job/beats.json = [{i, tag, sentence, t0, t1, payload}] (ENGINE_V6
   shared contract; read by editplan.beats_marks and soundplan.attach_beats).

Pure Python, no GPU, no network, < 0.2 s per script. Opt-in: nothing imports this unless look.v6 / DOC_CRAFT=v4.
CLI:
  python storyshape.py pick "Title" ["Title 2" ...]        the shape per title (+ why, engine, intro preset)
  python storyshape.py beats JOB [--shape S] [--dry]       job/beats.json from script.txt (+ outline.txt, words)
  python storyshape.py template SHAPE [--minutes M]        the beat sheet in seconds for a runtime
"""
import json
import re
import sys
from pathlib import Path

# ── 1. SHAPES (§18 + §26). beat = (p0 %, p1 %, NAME, rule, tags, core). core=False beats are dropped below 6 min.
SHAPES = {
 "EVENT": dict(
  when="a person's deed, an attack, an assassination, a heist, a disaster told as it happened",
  spine="chronology toward one act, then its price", answer="act starts 45-65 %; after-act >= 25-30 %",
  engines=["CLIMAX_EVE", "TRAILER"], intro="P1", tense="past", q_per_min=0.25, score=(6, 12),
  beats=[(0, 6, "COLD OPEN", "climax eve (in medias res) or a trailer built from the film's own later scenes; ends on the promise line", ["HOOK_END"], True),
         (5, 7, "REWIND", "one sentence: 'To understand how..., we have to go back to...'", ["TIME_JUMP"], True),
         (6, 16, "ORIGIN + THE OTHER SIDE", "the target's routine vs the agents' work; a cross-cut only when sources place both sides", ["DOOR"], True),
         (10, 20, "IRONY DOOR", "only when sourced: the viewer learns who knew what; from here every scene is read twice", ["REVEAL"], False),
         (16, 45, "ESCALATION", "a refrain planted 3x; a turn every 20-30 s; one <= 5-word verdict line closes each sub-scene; a clock from the sources' own dates", ["TURN", "VERDICT", "CLOCK"], True),
         (40, 46, "REFRAIN BROKEN", "'For the first time, ...'", ["REVEAL"], False),
         (45, 65, "THE ACT", "slow time; the picture carries the moment (score block); the voice does not speed up", ["SET_PIECE", "SCORE_BLOCK", "DECISION"], True),
         (58, 62, "RE-GOAL", "one paragraph: what is still unresolved and its end condition", ["DOOR"], False),
         (65, 93, "THE PRICE", "who pays, tied to the act by name; a betrayal before the love line; the longest holds", ["FACT_HOLE", "QUOTE", "CALLBACK"], True),
         (93, 100, "ENDING", "fates; the bookend image; one line that recasts the title; stop", ["CALLBACK"], True)]),
 "MYSTERY": dict(
  when="'What happened to X', a vanishing, a sinking or death no one could explain",
  spine="doomed routine or end-first evidence -> vanishing -> search -> the find -> the night told again -> meaning",
  answer="the find ~66-74 %, the cold open returns at 74-94 %", engines=["DOOMED_ROUTINE", "END_FIRST"],
  intro="P7", tense="past", q_per_min=0.15, score=(6, 12),
  beats=[(0, 20, "DOOMED ROUTINE / END-FIRST EVIDENCE", "present tense; the stake person + one private detail; false safety (a scale brag); the doom only in the last two lines + a time-span gap line", ["HOOK_END"], True),
         (20, 32, "THE VANISHING", "past tense from here; a negation list ('No X, no Y, no Z.'); short 'But they found nothing.' turns; the official verdict", ["TURN", "FACT_HOLE", "VERDICT"], True),
         (30, 33, "FALSE LEAD", "the obvious suspicion (cover-up, sabotage, curse) as an act stinger, only one the sources record", ["DOOR"], True),
         (33, 44, "CONTEXT", "the object's world (design, money, era) in the past tense; ends '...might have been there from the start'", ["DOOR"], True),
         (44, 66, "THE INVESTIGATOR", "someone who refuses the verdict; evidence accumulates; the institution heard once in its own words; the low point", ["QUOTE", "TURN"], False),
         (66, 74, "THE FIND", "the one montage of the film; 'Everyone was wrong.'", ["REVEAL", "SCORE_BLOCK"], True),
         (74, 92, "RECONSTRUCTION (BOOKEND)", "'N years earlier'; the cold open's first words return; the failure chain step by step; the slowest act", ["CALLBACK", "SET_PIECE", "TIME_JUMP"], True),
         (92, 97, "DOUBLE REVERSAL", "only when sourced: the protagonists' own theory also wrong -> 'But that didn't matter.' -> the false lead turned a quarter", ["TURN"], False),
         (97, 100, "MEANING", "what changed because of them; the warmest picture", ["VERDICT"], True)]),
 "IRONY": dict(
  when="a sting, a double agent, a fraud, a con, a cover-up, a deception that fooled someone",
  spine="two plots; the viewer is told the hidden one at 12-22 % and watches every scene twice",
  answer="irony door 12-22 %", engines=["FALSE_BELIEF", "CLIMAX_EVE"], intro="P3", tense="past", q_per_min=0.25,
  score=(6, 12),
  beats=[(0, 6, "PREMISE + WHO IS IN THE DARK", "who believed what (only when a source records it), the turn, the reveal x2, a quantity question, a 2-3-word closer", ["HOOK_END"], True),
         (6, 9, "SECOND HOOK", "the target's dossier: name / age / the one fact the story will break", [], False),
         (9, 17, "SURFACE PLOT", "goal -> method -> first transgression -> rules; a minor character planted early", ["DOOR"], True),
         (12, 22, "IRONY DOOR", "the hidden side as a dated, sourced beat ('Three weeks earlier, in another office, ...')", ["REVEAL", "TIME_JUMP"], True),
         (22, 26, "THESIS ANTITHESIS", "'This was never about X. It was about Y.' (same verb, object swapped)", ["VERDICT"], False),
         (25, 47, "CROSS-CUT", "both sides; the hidden one in short inserts", ["TURN"], True),
         (47, 60, "THE ACT", "the picture and real voices carry it; little narration", ["SCORE_BLOCK", "QUOTE"], True),
         (60, 93, "RE-GOAL -> BETRAYAL -> REVEAL", "the false assumption voiced, then contradicted by the next fact", ["REVEAL", "DECISION"], True),
         (93, 100, "TRUTH + EPILOGUE", "a summary count/duration line; fates", ["CALLBACK"], True)]),
 "JOURNEY": dict(
  when="an expedition, an escape, a voyage, a survival, a crossing",
  spine="one need per chapter, each solution exposes the next; a distance/time ledger",
  answer="midpoint prestige 39-47 %, climax 83-90 %", engines=["ODDS", "CLIMAX_EVE"], intro="P1", tense="past",
  q_per_min=0.25, score=(6, 12),
  beats=[(0, 4, "ODDS HOOK", "the event + a blunt odds line + a silence + 'And yet...' + the 3 things they had to do (a statement list)", ["HOOK_END"], True),
         (4, 15, "NEEDS LADDER I", "one need per chapter, each solution exposes the next; a coarse time unit (years, days)", ["DOOR", "TIME_JUMP"], True),
         (12, 16, "FORESHADOW", "one 'what is coming' statement", [], False),
         (16, 20, "THE LOW", "a time-stamped verdict line, ending on the task that remains", ["VERDICT", "FACT_HOLE"], True),
         (20, 36, "LADDER II", "failures; the through-line companion (an object, a letter) named by 30 %", ["TURN"], False),
         (39, 47, "MIDPOINT PRESTIGE", "one sentence says this moment mattered, then the picture carries it", ["SCORE_BLOCK"], True),
         (47, 66, "BUILD + EVE", "the plan; the night before; the goal number", ["CLOCK"], False),
         (66, 90, "THE JOURNEY", "the win condition stated at its start; a ledger of 4-6 progress numbers; the time unit shrinks to the clock", ["CLOCK", "SET_PIECE"], True),
         (90, 94, "VERDICT", "the hook's odds answered in the hook's own words", ["VERDICT", "CALLBACK"], True),
         (94, 100, "EPILOGUE", "the companion or promise paid", ["CALLBACK"], True)]),
 "QUESTION": dict(
  when="'How does X make money', 'Who pays for X', 'How X really works', 'Why does X...'",
  spine="one question, partial answers in chapters, one constraint explains all",
  answer="the real answer ~40 %, the twist ~86 %", engines=["ROLL_CALL"], intro="P6", tense="any", q_per_min=0.5,
  score=(0, 4),
  beats=[(0, 4, "ROLL-CALL + QUESTION + 3 ANSWERS", "3 named instances, what they share + one number, the question, 3 candidate answers (the 3rd the hidden one)", ["QUESTION", "HOOK_END"], True),
         (4, 14, "THE OBVIOUS ANSWER", "fully explained, then a false closure; the rule that will explain everything", ["VERDICT"], True),
         (13, 15, "OPEN-LOOP TEASER", "'Except there is one part...' + 'we'll come back to that'", ["DOOR"], False),
         (15, 40, "ANSWERS 2-3", "a chain: each opens 'If <last conclusion>, then who...?'; a real case with year + place", ["QUESTION", "TURN"], True),
         (38, 42, "LOOP PAID", "the hidden party named", ["REVEAL"], True),
         (40, 75, "HERO MECHANISM", "'Now remember' re-invokes the rule; the hero number said 3-5x; one opinion + hedge", ["CALLBACK"], True),
         (75, 90, "FINAL TWIST", "the strangest layer, aimed at the viewer", ["REVEAL"], True),
         (90, 100, "RECAP FROM THE CONSTRAINT", "'all of it exists because of that one rule' + the title answered", ["RECAP", "VERDICT"], True)]),
 "RANKING": dict(
  when="'Which X will Y first', 'the N most ...' with a verdict", spine="an elimination tournament, rules earned by cases, a spoken tally",
  answer="verdict 75-80 %", engines=["ROLL_CALL"], intro="P5", tense="any", q_per_min=0.5, score=(0, 4),
  beats=[(0, 3, "LINE-UP", "one flash per candidate in elimination order; the title phrase in sentence 3", ["HOOK_END"], True),
         (3, 6, "PARADOX", "'You would expect A. But not-A.' -> 'It comes down to...'", ["TURN"], True),
         (6, 50, "CASES", "suspicion -> 'but' -> mechanism -> a rule earned -> 'X is cleared' + caveat; a spoken tally after each", ["VERDICT", "DOOR"], True),
         (50, 76, "FINAL", "the last two head to head on all rules; loop 1 paid", ["TURN"], True),
         (76, 78, "VERDICT", "the title phrase, said once", ["VERDICT", "REVEAL"], True),
         (78, 93, "STEELMAN + CONSEQUENCES", "'Now, to be fair...'; every cleared candidate's exposure", ["QUOTE"], False),
         (93, 100, "LOOPS RETURN + SELF-DOUBT", "both loops paid; how the order could change; the verdict restated", ["CALLBACK"], True)]),
 "LIST": dict(
  when="'N ways...', 'every ...', '... that turned out true', 'N secrets/facts/conspiracies'",
  spine="N items on one template + 'why' + recap", answer="the strongest item in the middle",
  engines=["MENU"], intro="P2", tense="any", q_per_min=0.35, score=(0, 4),
  beats=[(0, 5, "PREMISE + MENU", "a premise line (the conflict, not the topic) -> the how-question -> 'N things' promise -> N verbless menu fragments -> a thesis that upgrades the list", ["HOOK_END"], True),
         (5, 8, "GROUNDING", "where it all happens; '...one thing above all.'", ["DOOR"], False),
         (8, 82, "N ITEMS", "one template per item: dated opener -> identity facts -> 'But...' complication -> proof (a document, a real voice) -> the strangest detail + hedge -> a verdict line + a forward hand-off with the next item withheld; order: second-strongest first, strongest in the middle, third-strongest last", ["TIME_JUMP", "TURN", "VERDICT", "DOOR", "QUOTE"], True),
         (73, 88, "WHY", "3-4 'Maybe... / Or maybe...' hypotheses, each with who holds it; a 3-word verdict", ["FACT_HOLE"], False),
         (88, 95, "BONUS ITEM", "claim vs counter-claim from two sources", [], False),
         (95, 100, "RECAP + ANSWER", "one sentence re-listing every item in order, then the hook's question answered in 1-4 words", ["RECAP", "VERDICT", "CALLBACK"], True)]),
 "LENS": dict(
  when="'X is basically Y', 'why X is like Y', 'the real-life Y'", spine="an analogy supplies the chapters, a mirrored second half",
  answer="each half closes on a scored verdict", engines=["PARADOX_TRIPLE"], intro="P5", tense="any", q_per_min=0.5,
  score=(0, 4),
  beats=[(0, 5, "THESIS + PARADOX TRIPLE", "the thesis in one sentence -> 3 paradox questions -> the promise (the lens is public domain or generic)", ["QUESTION", "HOOK_END"], True),
         (5, 16, "FRAMEWORK", "'two ideas explain it' + why it matters to the viewer + a voiced objection + the roadmap", ["DOOR"], True),
         (16, 66, "PART 1", "one chapter per lens rule: rule -> 'the exact same thing' -> 3-5 real examples, escalating -> 'But this is not nearly enough'", ["TURN", "VERDICT"], True),
         (66, 71, "VERDICT 1 + BRIDGE", "a scored verdict said dry; the mirrored question for part 2", ["VERDICT", "QUESTION"], True),
         (71, 97, "PART 2", "the template replayed at ~40 % length; one sentence re-used with one word swapped", ["CALLBACK"], True),
         (97, 100, "VERDICT 2", "one line", ["VERDICT"], True)]),
 "SYSTEM": dict(
  when="'Why is escaping X so hard', 'what stands between A and B', 'how hard is it to ...'",
  spine="one person's night (a composite only when DISCLOSED) + system blocks", answer="midpoint reversal ~35 %, 'you' pivot ~80 %",
  engines=["CLIMAX_EVE", "ODDS"], intro="P7", tense="any", q_per_min=0.25, score=(0, 6),
  beats=[(0, 4, "CLOCK + PLACE + PERSON", "time + named place in the first words; a named (or disclosed composite) person + a numbered threat", ["HOOK_END"], True),
         (3, 6, "RESEARCH PROMISE", "the composite disclosed plainly (G2) + 'This is that story.'", [], True),
         (6, 35, "SCENE / SYSTEM", "scene beats every 25-75 s; each system block ends on a bridge back to the person", ["DOOR", "TURN"], True),
         (33, 37, "MIDPOINT REVERSAL", "'<the goal you picture> is not the finish line.'", ["REVEAL"], True),
         (37, 66, "BROADER SYSTEMS", "the person inside conditionals ('If he is caught here, ...')", ["TURN"], True),
         (64, 68, "OBJECTION", "the obvious shortcut voiced, dismantled with 3 facts", ["VERDICT"], False),
         (78, 82, "YOU-PIVOT", "the human mechanism ranked above the physical ones; two second-person lines", [], False),
         (82, 95, "FALSE ENDING", "'even in <goal> it does not end cleanly'", ["FACT_HOLE"], True),
         (95, 100, "TITLE DROP + RECAP", "a layered recap: 'It was never just X; it was A, then B, then C'", ["RECAP"], True)]),
 "ESSAY": dict(
  when="'How X became Y', 'X's success story', 'Why X is so rich/powerful', geopolitics, economics",
  spine="win -> why it was rare (a flashback that ends where the open began) -> what could take it away",
  answer="the agenda at ~54 %", engines=["TRAILER", "PARADOX_TRIPLE"], intro="P5", tense="any", q_per_min=0.25,
  score=(0, 4),
  beats=[(0, 8, "SEE-SAW HOOK", "win and threat alternate, each proven by a different kind of evidence; a tag line", ["HOOK_END"], True),
         (8, 12, "STAKES + PROMISE", "'to see how rare this is, ...' + one true silence", ["DOOR"], True),
         (12, 42, "FLASHBACK", "it ends where the cold open began; eras closed by verdict lines; one question as the act-1 cliff", ["TIME_JUMP", "VERDICT", "QUESTION"], True),
         (50, 55, "AGENDA", "the dangers as a numbered list", ["DOOR"], True),
         (55, 90, "AGENDA ITEMS", "one chapter per item; history slow, analysis fast", ["TURN"], True),
         (90, 93, "REPRISE", "the cold open's themes return", ["CALLBACK"], False),
         (93, 100, "ANTITHESIS", "what stayed the same, then what changed, in two short sentences; the final line pays the title", ["VERDICT"], True)]),
}
# §26g: the "...turned out true" item template (Robin's JFK title) — every bracket must come from sources.
LIST_TRUE_ITEM = ("each item runs SUSPICION (what people claimed, dated) -> the OFFICIAL LINE at the time -> the EVIDENCE that "
                  "surfaced (a named, dated document, release or hearing) -> a VERDICT in one flat line ('The documents "
                  "confirmed it.') -> what it did NOT prove (honesty line). Rank items by evidence strength, not shock.")

# §19 H2 hook engines (+ MENU = y03's list intro, INTROS P2). The writer picks ONE that fits the shape.
ENGINES = {
 "END_FIRST": "open on the physical remains of the ending, stack dated clues, show the worst one, let the viewer infer it, zoom out ('...ended in disaster')",
 "DOOMED_ROUTINE": "a normal day in the present tense, a stake person with ONE private detail, a scale brag (false safety), the doom said only in the last two sentences + a time-span line ('For N years nobody could say why.')",
 "CLIMAX_EVE": "the most visual documented moment of the middle, then 'To understand how..., we have to go back...'",
 "TRAILER": "a foil first -> the subject held back -> the name -> a thesis contrast -> a list of deeds -> 'This is the story of X, [epithet].'",
 "FALSE_BELIEF": "who believes what (named holder, sourced), the turn, the reveal twice (bigger second), a QUANTITY question, a 2-3-word closer",
 "ROLL_CALL": "3 named instances, what they share + one big number, the title as a question, 3 candidate answers with the 3rd the hidden one",
 "PARADOX_TRIPLE": "3 one-sentence questions, each two facts that should not coexist",
 "ODDS": "a blunt odds line, a silence, an 'And yet...' pivot",
 "MENU": "a premise line (the conflict) -> the how-question -> 'N things' -> N verbless menu fragments -> a thesis that upgrades the list",
}
# §25 the story -> picture/sound contract (the outline emits them per beat; storyshape puts them on sentences).
TAGS = ["HOOK_END", "DOOR", "VERDICT", "TURN", "REVEAL", "FACT_HOLE", "QUOTE", "SCORE_BLOCK", "DECISION", "SET_PIECE",
        "CALLBACK", "RECAP", "TIME_JUMP", "CLOCK", "QUESTION", "EVIDENCE"]
PLAN_KEYS = ["SHAPE", "HOOK ENGINE", "STORY", "HOOK", "PROMISE", "LOOPS", "PAYOFFS", "MOTIF", "BOOKEND", "REFRAIN",
             "IRONY", "CLOCK", "LEDGER", "RULES", "SUSPECTS", "FALSE LEAD", "REAL VOICES", "ROLES"]

# ── the shape picker (§18, §30 #2): style pin > outline SHAPE line > title rules. Ordered: first match wins.
_NUM = r"(\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|twenty|fifty|hundred)"
RULES = [
 ("LIST", r"turned out (to be )?true|conspiracies that|^every\b|\bevery (measure|way|time|thing|weapon)|\b" + _NUM +
          r"\b[^.?!]*\b(things|ways|facts|secrets|reasons|mistakes|conspiracies|theories|inventions|weapons|measures|rules|"
          r"signs|lies|myths|tricks|ideas|places|habits|rules|times|levels)\b", "a list title ('N things', 'turned out true')"),
 ("RANKING", r"\bwhich\b.*\b(first|next|last|will)\b|\branked\b|\branking\b|\bfrom (best|worst) to\b", "a ranking question"),
 ("LENS", r"\bis (basically|just|secretly|really) (a|an|the)?\b|\bthe real[- ]life\b|\bwhy .* is like\b", "an 'X is basically Y' lens"),
 ("SYSTEM", r"\bwhy is (it )?(escaping|leaving|getting|crossing)\b|\bso hard\b|\bimpossible to (escape|leave|cross)\b|"
            r"\bwhat stands between\b|\bhow hard is it\b", "a 'why is escaping X so hard' system"),
 ("MYSTERY", r"\bwhat (really )?happened (to|at|on)\b|\bwhatever happened\b|\bmyster|\bunsolved\b|\bvanish|\bdisappear|"
             r"\bno ?one (could )?explain|\bnobody (could )?explain|\bghost ship\b|\bnever found\b|\bco se stalo|"
             r"\bco się stało|\bwas (geschah|ist mit)|\bzáhad|\bzagadk|\brätsel", "a 'what happened to X' mystery"),
 ("JOURNEY", r"^(you|du|jesteś|jsi|you're|you are)\b|\byour life\b|\bdein leben\b|\btwoje życie\b|\btvůj život\b|"
             r"\bescaped?\b|\bexpedition\b|\bsurviv|\bstranded\b|\bcastaway\b|\bvoyage\b|\btrek\b|\bmarooned\b|"
             r"\badrift\b|\bútěk|\bucieczk|\bflucht|\b(a|one) day (in the life|of)\b|\bjeden den\b|\bjeden dzień\b|\bein tag (im|von)\b",
             "an escape / survival / voyage / second-person life"),
 ("IRONY", r"\bsting\b|\bdouble agent\b|\bfraud\b|\bcon (man|artist)\b|\bscam\b|\bfooled\b|\btricked\b|\bduped\b|"
           r"\bcover[- ]?up\b|\bset[- ]up\b|\bundercover\b|\bspy who\b|\bmole\b|\bhoax\b|\bponzi\b|\bimpostor\b|\bsold the\b|"
           r"\bdead man who\b|\bdeceiv|\boszuk|\bpodvod", "a deception / sting / fraud"),
 ("QUESTION", r"\bwho (really |actually )?pays\b|\bhow (do|does|did) .* (make|made) money\b|\bhow .* really works?\b|"
              r"\bwhere does .* (money|go)\b|\bhow .* (afford|profit|funded)\b|\bwho (owns|controls|funds)\b", "a money / mechanism question"),
 ("ESSAY", r"\bhow .* became\b|\bthe rise (and fall )?of\b|\bsuccess stor|\bwhy .* (is|are|was|were) so (rich|poor|powerful|"
           r"strong|weak|small|big|cheap|expensive)\b|\bwent from .* to\b|\bricher than\b|\bthat (built|changed|created|made)\b|"
           r"\bwhy .* (split|collapsed?|won|lost)\b|\bhow .* (won|lost|got rich)\b", "a 'how X became Y' essay"),
 ("QUESTION", r"^(how|why|who|what|where|jak|proč|dlaczego|warum|wie)\b", "a how/why question title"),
]


def pick_shape(title: str, pinned: str = "", outline: str = "") -> dict:
    """{shape, why, engine, intro, tense, alt} for a title. A style's "story_shape" pin wins, then the outline's own
    SHAPE line (the LLM confirms or corrects the regex pick there), then the title rules; EVENT is the default."""
    for src, val in (("style pin", pinned), ("outline SHAPE line", parse_plan(outline).get("SHAPE", "") if outline else "")):
        s = _shape_word(val)
        if s:
            return _info(s, src)
    t = " ".join(str(title or "").lower().replace("’", "'").split())
    hits = [(s, why) for s, rx, why in RULES if re.search(rx, t)]
    if hits:
        out = _info(hits[0][0], "title: " + hits[0][1])
        out["alt"] = [s for s, _ in hits[1:] if s != hits[0][0]][:2]
        return out
    return _info("EVENT", "default: a deed, an attack, a person or a disaster told as it happened")


def _shape_word(v: str) -> str:
    m = re.search(r"\b(EVENT|MYSTERY|FATE|IRONY|HIDDEN PLOT|JOURNEY|LADDER|QUESTION|EXPLAINER|RANKING|LIST|LENS|SYSTEM|ESSAY|"
                  r"WIN-THREAT)\b", str(v or "").upper())
    if not m:
        return ""
    return {"FATE": "MYSTERY", "HIDDEN PLOT": "IRONY", "LADDER": "JOURNEY", "EXPLAINER": "QUESTION",
            "WIN-THREAT": "ESSAY"}.get(m.group(1), m.group(1))


def _info(shape: str, why: str) -> dict:
    s = SHAPES[shape]
    return {"shape": shape, "why": why, "engine": s["engines"][0], "engines": s["engines"], "intro": s["intro"],
            "tense": s["tense"], "q_per_min": s["q_per_min"], "alt": []}


def template(shape: str, minutes: float, title: str = "") -> list:
    """The beat sheet in seconds for this runtime. Below 6 minutes only the core beats stay (a 3-minute film tells
    one spine, not ten beats)."""
    sec = max(30.0, float(minutes) * 60)
    rows = [b for b in SHAPES[shape]["beats"] if b[5] or minutes >= 6]
    out = [{"t0": round(b[0] * sec / 100), "t1": round(b[1] * sec / 100), "beat": b[2], "rule": b[3], "tags": b[4]}
           for b in rows]
    hook = round(min(30.0, max(15.0, 0.08 * sec)))      # a cold open needs 15-30 s even in a short film (INTROS §11b)
    if out and out[0]["t1"] < hook:
        out[0]["t1"] = hook
        for b in out[1:]:
            b["t0"], b["t1"] = max(b["t0"], hook), max(b["t1"], hook + 5)
    return out


def _mmss(s: float) -> str:
    return f"{int(s // 60)}:{int(s % 60):02d}"


def shape_block(shape: str, minutes: float, title: str = "") -> str:
    """The shape's beat sheet as prompt prose (prompts_v4 puts it under the CORE)."""
    s = SHAPES[shape]
    lines = [f"STORY SHAPE: {shape} — {s['spine']}. Where the answer sits: {s['answer']}.",
             "Plan the beats on this sheet (times for this runtime; a beat may be skipped when the sources hold nothing "
             "for it, never faked):"]
    for b in template(shape, minutes, title):
        lines.append(f"- {_mmss(b['t0'])}-{_mmss(b['t1'])} {b['beat']}: {b['rule']}. TAGS {', '.join(b['tags']) or '-'}")
    if shape == "LIST" and re.search(r"turned out|true", str(title), re.I):
        lines.append("- '...turned out true' items: " + LIST_TRUE_ITEM)
    lines.append("Hook engine for this shape: " + " OR ".join(f"{e} ({ENGINES[e]})" for e in s["engines"]) + ".")
    return "\n".join(lines)


# ── 2. the v4 plan (outline) parser — plan lines are notes for the writer, never narrated (§27c).
_KEY_RX = re.compile(r"^\s*[*_#>\- ]*(" + "|".join(re.escape(k) for k in PLAN_KEYS) + r")\s*[*_]*\s*[:=—-]\s*(.*)$", re.I)
_BEAT_RX = re.compile(r"^\s*[*_#>\- ]*(?:BEAT\s+(\d+)|(\d+)[.)])\s*[*_]*\s*(.*)$", re.I)
_TAGS_RX = re.compile(r"\bTAGS?\s*[:=]\s*\[?([A-Z_ ,/|+-]{3,})\]?", re.I)
_EVID_RX = re.compile(r"\bEVIDENCE\s*[:=]\s*(public|secret|hypothetical)", re.I)


def parse_plan(outline: str) -> dict:
    """{KEY: text} for the plan lines + "beats": [{n, label, text, tags, evidence}]. Tolerant of markdown. When the
    outline labels its beats "BEAT n" only those are beats (numbered plan items stay plan text)."""
    text = str(outline or "")
    labelled = bool(re.search(r"(?im)^\s*[*_#>\- ]*BEAT\s+\d+", text))
    plan, beats, cur_key = {}, [], None
    for raw in text.splitlines():
        line = raw.rstrip()
        mb = _BEAT_RX.match(line)
        if mb and (mb.group(1) or not labelled) and not (cur_key and not labelled and not beats and mb.group(2)
                                                          and cur_key in ("LOOPS", "PAYOFFS", "REAL VOICES", "RULES")):
            beats.append({"n": int(mb.group(1) or mb.group(2)), "label": mb.group(3)[:160], "text": mb.group(3)})
            cur_key = None
            continue
        mk = _KEY_RX.match(line)
        if mk and (not beats or mk.group(1).upper() in ("SHAPE", "HOOK ENGINE", "PROMISE", "LOOPS", "PAYOFFS",
                                                         "MOTIF", "BOOKEND")):
            key = mk.group(1).upper()
            plan[key] = (plan.get(key, "") + " " + mk.group(2)).strip()
            cur_key = key
            continue
        if not line.strip():
            cur_key = None
            continue
        if beats:
            beats[-1]["text"] += "\n" + line
        elif cur_key:
            plan[cur_key] += "\n" + line.strip()
    for b in beats:
        tags = []
        for m in _TAGS_RX.finditer(b["text"]):
            tags += [t for t in re.split(r"[ ,/|+]+", m.group(1).upper().strip()) if t in TAGS]
        b["tags"] = list(dict.fromkeys(tags))
        ev = _EVID_RX.search(b["text"])
        b["evidence"] = ev.group(1).lower() if ev else ""
    plan["beats"] = beats
    return plan


def plan_items(value: str) -> list:
    """A plan line's items (bullets, numbered, ';' separated); 'none' -> []."""
    v = str(value or "").strip()
    if not v or re.fullmatch(r"(none|n/?a|-)\.?", v, re.I):
        return []
    parts = re.split(r"\n\s*(?:[-*•]|\d+[.)])\s*|;\s+|\n", v)
    return [p.strip(" -*•") for p in parts if len(p.strip(" -*•")) > 2 and not re.fullmatch(r"none\.?", p.strip(), re.I)]


# ── 3. the narration as sentences, paragraphs, chapters (markers out)
_SPLIT = re.compile(r"(?<=[.!?…])[\"'”’)]*\s+(?=[\"'“„(]?[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽŁŚŻŹĆŃÄÖÜ0-9])")


def narration(script: str) -> list:
    """[{i, text, para, chapter_start, clip_after, n}] — '## ' chapter lines and '[[...]]' lines are not narration."""
    out, para, ch_next = [], -1, False
    for block in re.split(r"\n\s*\n", str(script or "")):
        spoken = []
        for ln in block.splitlines():
            s = ln.strip()
            if re.match(r"^#{1,3}\s", s):
                ch_next = True
            elif s.startswith("[["):
                if out and re.match(r"^\[\[\s*clip", s, re.I):
                    out[-1]["clip_after"] = s.strip("[]").split(":", 1)[-1].strip()
            elif s:
                spoken.append(s)
        if not spoken:
            continue
        para += 1
        for k, sen in enumerate(x.strip() for x in _SPLIT.split(" ".join(spoken)) if x.strip()):
            out.append({"i": len(out), "text": sen, "para": para, "chapter_start": ch_next and k == 0, "n": len(sen.split())})
        ch_next = False
    return out


# ── 4. beat tags on the narration (§25). The outline's per-beat TAGS/EVIDENCE + what the sentences themselves show.
STOP = set("""about above after again against also although among another around because been before being below
between both could does doing down during each even every from further have having here into itself just more most
much never once only other over same should since some such than that their theirs them then there these they this
those through under until very were what when where which while whom will with would your yours year years later
first last still just into onto upon said says told""".split())
TURN_RX = re.compile(r"^(but|yet|however|instead|until|except|and yet|still|ale|jenže|avšak|však|lecz|jednak|aber|doch|"
                     r"jedoch)\b", re.I)
TIME_RX = re.compile(r"^(in|on|by|at|after|before|that|this|the next|early|late|back in|v roce|w roku|im jahr|am)?\s*"
                     r"((the )?(spring|summer|autumn|fall|winter|night|morning|evening|dawn|day|week|month|year) of\s+)?"
                     r"((january|february|march|april|may|june|july|august|september|october|november|december)\b|"
                     r"\d{1,2}(st|nd|rd|th)?\s+(january|february|march|april|may|june|july|august|september|october|"
                     r"november|december)|1[5-9]\d\d|20\d\d|(one|two|three|four|five|six|seven|eight|nine|ten|\d+|a|"
                     r"weeks|months|years|days|hours|decades)\s+(\w+\s+)?(days?|weeks?|months?|years?|hours?|decades?)\s+"
                     r"(later|earlier|after|before|pass|passed)|nineteen|twenty|the next (day|morning|night|year))", re.I)
FACT_RX = re.compile(r"\bno ?one (knew|knows|could)|\bnobody (knew|knows|could)|\bnever (found|recovered|seen again|"
                     r"came back|returned|explained)|\bremains? (a mystery|unexplained|unsolved)|\ball (\w+ )?(men|crew|"
                     r"aboard|passengers|hands)\b|\b(were|was) (killed|executed|shot|lost)\b|\bdied\b|\blost their lives|"
                     r"\bbodies\b|\bnikdo nev|\bnikt nie wie|\bniemand wei", re.I)
REVEAL_RX = re.compile(r"^(as it turned out|none other than|and sure enough|it was|the answer|in reality|in fact|the truth)\b",
                       re.I)
RECAP_RX = re.compile(r"so what do we (have|know)|questions? (were|was) left open|to recap|it was never just|"
                      r"all of it (exists|happened) because", re.I)
CTA_RX = re.compile(r"\bsubscribe\b|\bodebírat\b|\bsubskryb|\babonnier|\bnext (story|video)\b", re.I)
DECIDE_RX = re.compile(r"\b(orders?|ordered|decides?|decided|chooses|chose|refuses?|refused|agrees?|agreed|signs?|signed|"
                       r"votes?|voted|gives? the order|gave the order|says? yes|said yes|says? no|said no)\b", re.I)
YEAR_HEAD = re.compile(r"^(\S+\s+){0,3}\S*(1[5-9]\d\d|20\d\d)\b")
CLOCK_RX = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty|thirty|forty|fifty)\s+"
                      r"(minutes|hours|days|weeks)\b|\b\d{1,2}[:.]\d{2}\b|\bmidnight\b|\bdawn\b", re.I)


def _cw(text: str) -> set:
    return {w.lower().rstrip("s") for w in re.findall(r"[A-Za-zÀ-ž][A-Za-zÀ-ž'’-]{3,}|\d{2,}", text)
            if w.lower() not in STOP}


def _align_beats(sents: list, beats: list) -> dict:
    """paragraph -> beat index, monotonic, by content-word overlap (DP). {} when there are no beats."""
    paras = sorted({s["para"] for s in sents})
    if not beats or not paras:
        return {}
    pw = {p: _cw(" ".join(s["text"] for s in sents if s["para"] == p)) for p in paras}
    bw = [_cw(b["label"] + " " + b["text"]) for b in beats]
    P, B = len(paras), len(beats)
    sc = [[len(pw[p] & bw[j]) / (1 + len(bw[j])) ** 0.5 for j in range(B)] for p in paras]
    dp = [[-1e9] * B for _ in range(P)]
    bk = [[0] * B for _ in range(P)]
    for j in range(B):
        dp[0][j] = sc[0][j] - 0.5 * j                       # starting late costs a little
    for i in range(1, P):
        best, arg = -1e9, 0
        for j in range(B):
            if dp[i - 1][j] > best:
                best, arg = dp[i - 1][j], j
            dp[i][j] = best + sc[i][j]
            bk[i][j] = arg
    j = max(range(B), key=lambda k: dp[P - 1][k])
    out = {}
    for i in range(P - 1, -1, -1):
        out[paras[i]] = j
        j = bk[i][j]
    return out


def _cold_open_end(sents: list, beat_of: dict) -> int:
    """Index of the last cold-open sentence: the end of beat 1 when the plan is aligned, else the sentence before the
    first chapter line, else the first paragraphs up to >= 8 % of the words (capped at 25 %)."""
    total = sum(s["n"] for s in sents) or 1
    if beat_of:
        first = [s["i"] for s in sents if beat_of.get(s["para"], 0) == min(beat_of.values())]
        if first and sum(sents[k]["n"] for k in first) <= 0.3 * total:
            return first[-1]
    ch = [s["i"] for s in sents if s["chapter_start"] and s["i"] > 0]
    if ch and sum(s["n"] for s in sents[:ch[0]]) <= 0.3 * total:
        return ch[0] - 1
    acc = 0
    for s in sents:
        acc += s["n"]
        last_of_para = s["i"] + 1 >= len(sents) or sents[s["i"] + 1]["para"] != s["para"]
        if (acc >= max(35, 0.08 * total) and last_of_para) or acc >= 0.25 * total:
            return s["i"]
    return len(sents) - 1


def tag_script(script: str, outline: str = "", shape: str = "") -> list:
    """Beat-tag rows [{i, tag, sentence, payload}] for the narration (i = sentence index). Deterministic."""
    sents = narration(script)
    if not sents:
        return []
    plan = parse_plan(outline) if outline else {"beats": []}
    beats = plan.get("beats") or []
    beat_of = _align_beats(sents, beats)
    n = len(sents)
    rows = []

    def add(i, tag, **payload):
        if 0 <= i < n and CTA_RX.search(sents[i]["text"]):
            return                                      # the channel's sign-off is not a story beat
        if 0 <= i < n and not any(r["i"] == i and r["tag"] == tag for r in rows):
            rows.append({"i": i, "tag": tag, "sentence": sents[i]["text"], "payload": payload})

    hook = _cold_open_end(sents, beat_of)
    add(hook, "HOOK_END", words=sum(s["n"] for s in sents[:hook + 1]))
    total_w = sum(s["n"] for s in sents)
    acc = 0
    last_fact = -999.0
    cold = _cw(" ".join(s["text"] for s in sents[:hook + 1]))
    df = {}
    for s in sents:
        for w in _cw(s["text"]):
            df[w] = df.get(w, 0) + 1
    common = {w for w, c in df.items() if c > max(3, 0.08 * n)}     # the film's ever-present names are no callback
    cands = []
    for s in sents:
        i, t = s["i"], s["text"]
        pos = acc / max(1, total_w)                         # share of the narration before this sentence
        acc += s["n"]
        nxt = sents[i + 1] if i + 1 < n else None
        para_end = nxt is None or nxt["para"] != s["para"]
        if t.rstrip("\"'”’)").endswith("?"):
            add(i, "QUESTION")
            if nxt and nxt["n"] <= 8 and not nxt["text"].rstrip().endswith("?"):
                add(i + 1, "REVEAL", answer_to=i)
        if i > 1 and TURN_RX.match(t):
            add(i, "TURN")
        if REVEAL_RX.match(t) and i > hook:
            add(i, "REVEAL")
        dated = bool(TIME_RX.match(t) or YEAR_HEAD.match(t))
        if i > 0 and dated and (s["chapter_start"] or sents[i - 1]["para"] != s["para"] or s["n"] <= 6):
            add(i, "TIME_JUMP")
        if s["n"] <= 5 and para_end and i != hook and not t.endswith("?") and i > 1 and not dated:
            add(i, "VERDICT")
        if i > hook and FACT_RX.search(t) and acc - last_fact >= max(60, 0.06 * total_w):
            add(i, "FACT_HOLE")
            last_fact = acc
        if re.search(r"[\"“„«].{12,}[\"”“»]", t) or s.get("clip_after"):
            add(i, "QUOTE", clip=s.get("clip_after", ""))
        if RECAP_RX.search(t):
            add(i, "RECAP")
        if nxt and i != hook and (nxt["chapter_start"] or (para_end and TIME_RX.match(nxt["text"]))):
            add(i, "DOOR", next=nxt["text"][:60])
        if pos >= 0.75 and i > hook:
            shared = (cold - common) & _cw(t)
            if len(shared) >= 2:
                cands.append((len(shared), i, sorted(shared)[:6]))
    # callbacks to the cold open in the last quarter: the 3 strongest; the strongest one = the bookend (P3, E3)
    for k, (sc, i, shared) in enumerate(sorted(cands, reverse=True)[:3]):
        add(i, "CALLBACK", cold_open=shared, bookend=k == 0)
    # plan PAYOFFS: the last mention of a planted noun in the second half is its payoff
    for item in plan_items(plan.get("PAYOFFS", "")):
        keys = [w for w in _cw(item.split("->")[0]) if len(w) >= 5][:3]
        hits = [s["i"] for s in sents if keys and sum(k in _cw(s["text"]) for k in keys) >= min(2, len(keys))]
        if len(hits) >= 2 and hits[-1] > n // 2:
            add(hits[-1], "CALLBACK", payoff=item[:80], plant=hits[0])
    # the plan's per-beat tags that only the plan can know (§25)
    for b_idx, b in enumerate(beats):
        idx = [s["i"] for s in sents if beat_of.get(s["para"]) == b_idx]
        if not idx:
            continue
        for tag in b["tags"]:
            if tag == "SCORE_BLOCK":
                add(idx[-1], tag, gap_after_s=15 if total_w > 900 else 4, beat=b["n"])
            elif tag == "SET_PIECE":
                add(idx[0], tag, beat=b["n"])
            elif tag == "CLOCK":                        # only on a sentence that really carries a time
                k = next((j for j in idx if CLOCK_RX.search(sents[j]["text"]) or TIME_RX.match(sents[j]["text"])), None)
                if k is not None:
                    add(k, tag, beat=b["n"])
            elif tag == "DECISION":                     # the line that commits someone; none -> no tag
                k = next((j for j in idx if DECIDE_RX.search(sents[j]["text"])), None)
                if k is not None:
                    add(k, tag, gap_before_s=2.0, beat=b["n"])
            elif tag == "DOOR" and idx[-1] != hook:
                add(idx[-1], tag, beat=b["n"])
        if b["evidence"]:
            add(idx[0], "EVIDENCE", kind=b["evidence"], beat=b["n"], last=idx[-1])
    if shape:
        for r in rows:
            r["payload"].setdefault("shape", shape) if r["tag"] == "HOOK_END" else None
    return sorted(rows, key=lambda r: (r["i"], TAGS.index(r["tag"]) if r["tag"] in TAGS else 99))


# ── 5. on the voice clock -> job/beats.json
def _fold(w: str) -> str:
    import unicodedata
    w = unicodedata.normalize("NFKD", str(w).lower().replace("ł", "l").replace("ß", "ss"))
    return re.sub(r"[^\w]", "", "".join(c for c in w if not unicodedata.combining(c)))


def load_words(job: Path) -> list:
    """[{w, s, e}] from job/words_heard.json > words_onset.json > words.json (rows or dicts); [] when none."""
    for name in ("words_heard.json", "words_onset.json", "words.json"):
        p = Path(job) / name
        if not p.exists():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            data = data.get("words") or data.get("segments") or []
        out = []
        for r in data:
            w, s, e = (r[0], r[1], r[2]) if isinstance(r, (list, tuple)) and len(r) >= 3 else \
                ((r.get("w", r.get("word")), r.get("s", r.get("start")), r.get("e", r.get("end"))) if isinstance(r, dict)
                 else (None, None, None))
            try:
                out.append({"w": str(w), "s": float(s), "e": float(e)})
            except (TypeError, ValueError):
                continue
        if out:
            return out
    return []


def clock(rows: list, script: str, words: list) -> list:
    """Add t0/t1 (seconds on the voice) to every row by aligning the script's sentences to the heard words."""
    import difflib
    sents = narration(script)
    toks, owner = [], []
    for s in sents:
        for w in s["text"].split():
            f = _fold(w)
            if f:
                toks.append(f)
                owner.append(s["i"])
    heard = [_fold(w["w"]) for w in words]
    span = {}
    for a, b, size in difflib.SequenceMatcher(None, toks, heard, autojunk=False).get_matching_blocks():
        for k in range(size):
            i = owner[a + k]
            lo, hi = span.get(i, (b + k, b + k))
            span[i] = (min(lo, b + k), max(hi, b + k))
    times = {}
    for s in sents:
        if s["i"] in span:
            lo, hi = span[s["i"]]
            times[s["i"]] = (round(words[lo]["s"], 3), round(words[hi]["e"], 3))
    known = sorted(times)
    for s in sents:                                     # interpolate the few sentences whisper never matched
        if s["i"] not in times and known:
            prev = max([k for k in known if k < s["i"]], default=None)
            nxt = min([k for k in known if k > s["i"]], default=None)
            t0 = times[prev][1] if prev is not None else 0.0
            t1 = times[nxt][0] if nxt is not None else (words[-1]["e"] if words else t0)
            times[s["i"]] = (round(t0, 3), round(max(t0, t1), 3))
    for r in rows:
        r["t0"], r["t1"] = times.get(r["i"], (None, None))
    return rows


def write_beats(job, shape: str = "", dry: bool = False) -> list:
    """job/beats.json from job/script.txt (+ outline.txt, title.txt, words). Returns the rows."""
    job = Path(job)
    src = job / "script.chapters.txt" if (job / "script.chapters.txt").exists() else job / "script.txt"
    script = src.read_text(encoding="utf-8")              # the chapter-line version keeps the doors
    outline = (job / "outline.txt").read_text(encoding="utf-8") if (job / "outline.txt").exists() else ""
    title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0] if (job / "title.txt").exists() else ""
    shape = shape or pick_shape(title, outline=outline)["shape"]
    rows = tag_script(script, outline, shape)
    words = load_words(job)
    rows = clock(rows, script, words) if words else [dict(r, t0=None, t1=None) for r in rows]
    rows = [{"i": r["i"], "tag": r["tag"], "sentence": r["sentence"], "t0": r["t0"], "t1": r["t1"], "payload": r["payload"]}
            for r in rows]
    if not dry:
        (job / "beats.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return rows


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if not a:
        print(__doc__)
        return 1
    if a[0] == "pick":
        for t in a[1:]:
            p = pick_shape(t)
            print(f"{p['shape']:<9} {p['engine']:<15} intro {p['intro']}  alt {p['alt']}  — {t}  [{p['why']}]")
    elif a[0] == "template":
        m = float(a[a.index("--minutes") + 1]) if "--minutes" in a else 15.0
        print(shape_block(a[1].upper(), m))
    elif a[0] == "beats":
        shape = a[a.index("--shape") + 1].upper() if "--shape" in a else ""
        rows = write_beats(a[1], shape, dry="--dry" in a)
        from collections import Counter
        c = Counter(r["tag"] for r in rows)
        print(f"{len(rows)} tags: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))
        print("timed" if rows and rows[0]["t0"] is not None else "untimed (no words file yet)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
