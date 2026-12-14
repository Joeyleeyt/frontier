"""Engine v6 story module tests (storyshape + prompts_v4 + lint4). Run: /usr/bin/python3 tests/test_storycraft.py
(or pytest). The lint gate is calibrated on the 15 reference transcripts (~/frontier_refs/jobs); skipped when absent."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import lint4          # noqa: E402
import prompts_v4     # noqa: E402
import storyshape     # noqa: E402

REFS_OK = lint4.REFS.is_dir() and any(lint4.REFS.glob("y15_*"))


PICKS = [
    ("JFK Conspiracies That Turned Out True", "LIST"),
    ("What Happened To The Fastest Ocean Liner Ever Built?", "MYSTERY"),
    ("Operation Anthropoid: The Plot to Kill Hitler's Hangman", "EVENT"),
    ("Operation Mincemeat: The Dead Man Who Fooled Hitler", "IRONY"),
    ("Which G7 Country Will Go Bankrupt First?", "RANKING"),
    ("Why Is Escaping North Korea So Hard?", "SYSTEM"),
    ("North Korea Is Basically 1984", "LENS"),
    ("Who Really Pays for Airports?", "QUESTION"),
    ("Why Argentina Went From Rich to Broke", "ESSAY"),
]


def test_shape_picker():
    for title, shape in PICKS:
        assert storyshape.pick_shape(title)["shape"] == shape, title


def test_outline_shape_line_wins():
    assert storyshape.pick_shape("Some Title", outline="SHAPE: MYSTERY — a fate")["shape"] == "MYSTERY"


def test_every_shape_has_a_sheet_and_prompt():
    for s in storyshape.SHAPES:
        o, sb, info = prompts_v4.craft("A title", 15, shape=s)
        assert info["shape"] == s and "STORY SHAPE: " + s in o and "[SHAPE]" not in o and "[NPAY]" not in o
        assert storyshape.template(s, 3)[0]["t1"] >= 15          # a cold open keeps >= 15 s in a short film


SCRIPT = """October 1961, the port of Hallam. The ore carrier Corvina leaves three hours late.

Her captain is fifty-one. By dawn she will be gone. For twenty-two years, nobody could say why.

## The Search | dark

In 1962 the inquiry met in London. But it found nothing. No wreck, no lifeboat, no oil.

So what was in the hold? Iron ore.

In 1984 a diver found the bow. The same bow the inspectors had signed.

The diver's report ran to forty pages, and the inquiry in London read every one of them twice before it said a word.
It named the weld that failed, the yard that made it, and the inspector who signed it in the spring of 1960.
For the families in Hallam, the answer came twenty-two years late, and it changed the rules for every ore carrier
that sailed after it."""


def test_beats_rows_and_contract():
    rows = storyshape.tag_script(SCRIPT, "", "MYSTERY")
    tags = {r["tag"] for r in rows}
    assert {"HOOK_END", "QUESTION", "REVEAL", "TURN", "TIME_JUMP"} <= tags
    hook = next(r for r in rows if r["tag"] == "HOOK_END")
    assert not any(r["tag"] == "FACT_HOLE" and r["i"] <= hook["i"] for r in rows)   # never in the cold open
    assert hook["sentence"].startswith("For twenty-two years")       # the line before the first chapter
    for r in rows:
        assert set(r) == {"i", "tag", "sentence", "payload"} and r["tag"] in storyshape.TAGS


def test_plan_parser_reads_v4_lines():
    plan = storyshape.parse_plan("SHAPE: MYSTERY\nLOOPS:\n1. why | 1 | 5\n2. who | 2 | 6\nPAYOFFS: bow -> beat 6; "
                                 "inspector signature -> beat 6\n\nBEAT 1 (0:00-0:20) DOOMED ROUTINE\nTAGS: HOOK_END\n"
                                 "EVIDENCE: public\nBEAT 2 (0:20-0:40) THE VANISHING\nTAGS: TURN, FACT_HOLE")
    assert plan["SHAPE"] == "MYSTERY" and len(storyshape.plan_items(plan["LOOPS"])) == 2
    assert [b["tags"] for b in plan["beats"]] == [["HOOK_END"], ["TURN", "FACT_HOLE"]]
    assert plan["beats"][0]["evidence"] == "public"


def test_v3_outline_fails_the_plan_checks():
    v3 = "STORY: x\nHOOK: y\nROLES: z\nPAYOFFS: a; b\n\n1. Cold open\n2. Bridge"
    ids = {c for c, _ in lint4.plan_failures(v3, SCRIPT, 3)}
    assert {"D16", "D18", "D22", "§25"} <= ids


def test_present_tense_story_fails_for_story_shapes_only():
    present = " ".join(["The captain walks to the bridge and checks the chart again."] * 12
                       + ["He orders the engines to half speed while the radio is silent."] * 12)
    m = lint4.metrics(present, minutes=2)
    assert any("present tense" in w for _, w in lint4.failures(m, "EVENT"))
    assert not any("present tense" in w for _, w in lint4.failures(m, "QUESTION"))


def test_gate_passes_at_least_11_of_15_refs():
    if not REFS_OK:
        return                                           # reference transcripts not on this machine
    n = 0
    for key, shape in lint4.REF_SHAPES.items():
        _, text, mins = lint4._ref_words(key)
        n += not lint4.failures(lint4.metrics(text, mins), shape)
    assert n >= 11


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except AssertionError as e:
                fails += 1
                print("FAIL", name, e)
    sys.exit(1 if fails else 0)
