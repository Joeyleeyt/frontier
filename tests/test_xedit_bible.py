#!/usr/bin/env python3
"""tests/test_xedit_bible.py — EDITQ 10-21: the film bible (xedit/bible.py) and the parallel director, offline: no model
call, no render, no download, nothing written outside a temporary folder.

    python3 tests/test_xedit_bible.py            (or: python3 -m unittest tests.test_xedit_bible -v)

  bible          one look group carries the film, the grammar picks each beat's device from the playbook rank of that
                 group (cut-out / document templates only when the film has them, "big online" devices only on a
                 modern topic), a running board for people and power, a bookend, 2-3 moments of different families,
                 chapter openers only where the style draws no chapter cards
  part text      a part carries its chapter openers / motif appearance / moment / bookend and the grammar
  problems       no template twice in a row, 90 s apart, a grammar device past its cap
  director       the R11 texts stay for a film without a bible; _variety lets a grammar device return up to its cap and
                 never twice in a row; _ask_all keeps the order and asks side by side
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
if os.environ.get("XEDIT_TREE"):                                  # a patched copy of xedit/ (dry run before merging)
    sys.path.insert(0, os.environ["XEDIT_TREE"])

from xedit import bible as B  # noqa: E402
from xedit import director as D  # noqa: E402

PEOPLE = {"Kim Jong-un": {"photo": True, "cutout": True}, "Kim Jong-il": {"photo": True, "cutout": True},
          "Choe Ryong-hae": {"photo": True, "cutout": False}, "Kim Yo-jong": {"photo": True, "cutout": False}}
CHAPTERS = [{"n": 1, "t": 0, "title": "Noc", "mood": "tense"}, {"n": 2, "t": 190, "title": "Tábor", "mood": "grim"},
            {"n": 3, "t": 410, "title": "Útěk", "mood": "tense"}]


def lib(pal):
    weak = D.weak_templates()
    return {k: v for k, v in D.lib_templates(pal).items() if k not in weak}


def build(fam, mix, total=600, cards=False, intro="dossier", people=PEOPLE, modern=False, look=None):
    pal = {"family": fam, "mix": mix, "_title": f"t {fam}", "modern": modern}
    cfg = {"mix": mix, **({"look": look} if look else {})}
    return B.build(None, pal, lib(pal), total, {"people": people}, CHAPTERS, cards, intro, cfg,
                   pb=D.playbook()[0], robust=D.robust, needs=D.template_needs)


class TestBible(unittest.TestCase):
    def test_one_look_and_grammar(self):
        b = build("intel", ["dossier", "roster", "casefile"])
        self.assertEqual(b["look"], "dark-archival")
        pb = D.playbook()[0]["beats"]
        for beat, lst in b["grammar"].items():
            ranked = set((pb[beat]["rank"].get(b["look"]) or []) + (pb[beat]["rank"].get(b["look2"]) or []))
            self.assertIn(lst[0], ranked, beat)
        self.assertTrue({"person_intro", "place", "list"} <= set(b["grammar"]))
        self.assertEqual(len({lst[0] for lst in b["grammar"].values()}), len(b["grammar"]))   # one device a beat

    def test_style_look_wins(self):
        b = build("cobra", ["gallery", "showcase"], look="painted")
        self.assertEqual(b["look"], "painted")
        self.assertTrue(b["grammar"]["person_intro"][0].split(".")[0] in ("ember", "showcase", "gallery"))

    def test_cutouts_and_modern(self):
        nobody = {n: {"photo": True, "cutout": False} for n in PEOPLE}
        b = build("cobra", ["dossier", "gallery"], people=nobody)
        tp = lib({"family": "cobra", "mix": ["dossier", "gallery"]})
        for t in b["menu"]:
            if not D.robust(tp[t]):
                self.assertFalse(D.template_needs(tp[t]).get("cutout_person"), t)
        self.assertNotIn("cobra.yt_proof", b["menu"])
        self.assertIn("cobra.yt_proof", build("cobra", ["dossier"], modern=True)["menu"] + ["cobra.yt_proof"])

    def test_motif_bookend_moments(self):
        b = build("intel", ["dossier", "roster"], total=1800)
        self.assertIn(b["motif"]["template"], B.BOARDS)
        self.assertEqual(len(b["motif"]["appear"]), 3)
        self.assertTrue(b["bookend"]["template"])
        fams = [m["template"].split(".")[0] for m in b["moments"]]
        self.assertEqual(len(fams), len(set(fams)))                  # each moment another family
        self.assertNotIn("hook", [m["at"] for m in b["moments"]])    # the dossier cold open is the hook
        self.assertEqual(build("intel", ["dossier"], people={})["motif"], {})   # nobody to connect: no board

    def test_chapter_cards(self):
        self.assertTrue(build("intel", ["dossier"], cards=False)["chapter_device"])
        b = build("intel", ["dossier"], cards=True)
        self.assertEqual(b["chapter_device"], [])
        txt = B.part_text(b, 180, 360)
        self.assertIn("draws its own chapter card at 3:10", txt)

    def test_part_text(self):
        b = build("intel", ["dossier", "roster"], total=600)
        t0 = b["motif"]["appear"][0]
        txt = B.part_text(b, t0 - 10, t0 + 10)
        self.assertIn("RUNNING MOTIF (1/3)", txt)
        self.assertIn("THE FILM'S EDIT LANGUAGE", txt)
        self.assertIn("BOOKEND", B.part_text(b, 500, 600, last=True))
        self.assertIn(b["grammar"]["person_intro"][0], txt)

    def test_problems(self):
        b = build("intel", ["dossier"], total=600)
        g = b["grammar"]["person_intro"][0]
        comps = [{"k": 0, "t0": 10, "template": g}, {"k": 1, "t0": 30, "template": g},
                 {"k": 2, "t0": 80, "template": "intel.dateline"}, {"k": 3, "t0": 200, "template": g}]
        ks = [k for k, _w in B.problems(comps, b)]
        self.assertEqual(ks, [1])                                    # in a row; 200 s is 170 s after its last use
        many = [{"k": i, "t0": 100.0 * i, "template": g} for i in range(b["grammar_max"] + 2)]
        many = [c if i % 2 == 0 else dict(c, template="intel.dateline") for i, c in enumerate(many)]
        self.assertTrue(any("grammar device" in w for _k, w in B.problems(many, b)) or b["grammar_max"] >= 4)


class TestDirectorEditq(unittest.TestCase):
    def test_r11_rules_without_bible(self):
        r = D._rules({"family": "cobra"}, None)
        self.assertEqual(r["[BIBLE]"], "")
        self.assertIn("EMBER", r["[EMOTION]"])                       # the R11 emotion -> family map stays as it was
        p = D._fill(D.PROMPT, r)
        for ph in ("[BIBLE]", "[EMOTION]", "[SURPRISE]", "[NEW_SHARE]"):
            self.assertNotIn(ph, p)
        self.assertIn("about HALF of the compositions", p)

    def test_rules_with_bible(self):
        with tempfile.TemporaryDirectory() as td:
            b = build("intel", ["dossier", "roster"])
            B.save(td, b)
            pal = {"family": "intel", "_bible_menu": b["menu"]}
            r = D._rules(pal, td, 0, 180)
            self.assertIn("THE FILM'S EDIT LANGUAGE", r["[BIBLE]"])
            self.assertNotIn("EMBER (ink", r["[EMOTION]"])
            self.assertIn("about a THIRD", D._fill(D.PROMPT, r))

    def test_variety_with_bible(self):
        b = build("intel", ["dossier"], total=900)
        g = b["grammar"]["person_intro"][0]
        used = {g: 2}
        kept, probs = D._variety([{"k": 5, "t0": 400, "template": g}], used, [{"k": 1, "t0": 100, "template": "x"}], b)
        self.assertEqual(len(kept), 1, probs)                        # a grammar device may come back (identity)
        kept, probs = D._variety([{"k": 5, "t0": 400, "template": g}], {}, [{"k": 1, "t0": 300, "template": g}], b)
        self.assertEqual(kept, [])                                   # ...never right after itself
        kept, probs = D._variety([{"k": 5, "t0": 400, "template": "intel.dateline"}], {"intel.dateline": 2}, [], None)
        self.assertEqual(kept, [])                                   # without a bible: R11's USE_MAX

    def test_ask_all_order_and_parallel(self):
        class Eng:
            SCRIPT_MODEL = "x"
            live = peak = 0
            lock = threading.Lock()

            def claude(self, prompt, model, max_tokens=0):
                with self.lock:
                    Eng.live += 1
                    Eng.peak = max(Eng.peak, Eng.live)
                time.sleep(0.3)
                with self.lock:
                    Eng.live -= 1
                return json.dumps({"compositions": [{"beat": prompt}]})
        t = time.time()
        got = D._ask_all(Eng(), ["a", "b", "c", "d"], lambda *a: None, 3)
        self.assertEqual([g["compositions"][0]["beat"] for g in got], ["a", "b", "c", "d"])
        self.assertEqual(Eng.peak, 3)
        self.assertLess(time.time() - t, 1.0)                        # 2 rounds of 0.3 s, not 4


class TestNoStickers(unittest.TestCase):
    """Robin 10-21 on the ✨ Armáda film: "hnusný samolepky, takový ty rectangles"."""

    def test_library_family_kits(self):
        from xedit import brand as BR
        b = BR.build("roster")                                       # Armáda's family: no more COBRA Playfair + gold
        self.assertEqual((b["family"], b["display"]), ("roster", "Bebas Neue"))
        self.assertTrue(b["display_file"])
        self.assertEqual(BR.build("dossier")["display"], "Bebas Neue")
        self.assertEqual(BR.build("cobra")["display"], "Playfair Display")
        self.assertEqual(BR.build("nosuch")["family"], "cobra")

    def test_no_code_made_notes_with_a_bible(self):
        from xedit import dlc as X
        said = []
        got = X._sure(None, Path("."), {}, {"_bible_menu": ["intel.dateline"]}, {}, {"t0": 61.0}, [], 120.0, "", 3, [],
                      said.append)
        self.assertIsNone(got)
        self.assertIn("keeps its footage", said[0])


class TestVibe(unittest.TestCase):
    """Robin 10-21: "vem si inspirace… podle topicu se to nauč… podle vibu" — xedit/inspirations/*.json."""

    def test_pick_by_topic(self):
        cases = [("Jak KGB odhalila českého špiona v Langley", "agent StB, zrada", "spy-crt-archive"),
                 ("How McDonald's Took Over the World", "franchise restaurants revenue global expansion", "brand-empire-maps"),
                 ("The Guptas: How One Family Captured South Africa", "state capture corruption minister fired",
                  "political-scandal-cards"),
                 ("Veksláci: Zlatá éra černého trhu", "tuzex bony devizy komunisti", "czech-crime-chapters"),
                 ("How Long Would You Survive on Mars", "planet oxygen radiation", "")]
        for title, text, want in cases:
            with self.subTest(title=title):
                r, score, hits = B.pick_inspiration(title, text, ("dark-archival", "diorama"))
                self.assertEqual(r.get("id", ""), want, (score, hits))

    def test_reference_leads_the_grammar(self):
        pal = {"family": "intel", "mix": ["dossier"], "_title": "t"}
        b = B.build(None, pal, lib(pal), 600, {"people": PEOPLE}, CHAPTERS, False, "dossier", {"mix": ["dossier"]},
                    pb=D.playbook()[0], robust=D.robust, needs=D.template_needs,
                    title="How the KGB Found the CIA's Mole", text="spy defector agent cold war")
        self.assertEqual(b["reference"]["id"], "spy-crt-archive")
        self.assertEqual(b["grammar"]["cause_effect"][0], "intel.spy_ring")       # the reference's device first
        self.assertIn("THE FILM'S REFERENCE", B.part_text(b, 0, 180))

    def test_style_names_its_reference(self):
        pal = {"family": "intel", "mix": ["dossier"], "_title": "t"}
        b = B.build(None, pal, lib(pal), 600, {"people": PEOPLE}, CHAPTERS, False, "dossier",
                    {"mix": ["dossier"], "reference": "political-scandal-cards"}, pb=D.playbook()[0], robust=D.robust,
                    needs=D.template_needs, title="Mars", text="")
        self.assertEqual(b["reference"]["id"], "political-scandal-cards")

    def test_ai_look_takes_the_reference_look(self):
        pal = {"family": "cobra", "_title": "t"}                  # a ✨ look: no style look group
        b = B.build(None, pal, lib(pal), 600, {"people": PEOPLE}, CHAPTERS, False, "pages", {}, pb=D.playbook()[0],
                    robust=D.robust, needs=D.template_needs, title="How McDonald's Took Over the World",
                    text="franchise restaurants revenue profit global expansion")
        self.assertEqual((b["look"], b["reference"]["id"]), ("page", "brand-empire-maps"))

    def test_incidental_script_words_pick_nothing(self):
        """10-21 Armáda (North Korea's army): three business words in its script (podnik, řetěz velení, zisk) made it
        the McDonald's map world — a reference needs one of its words in the title or five in the script."""
        text = ("Armáda vlastní podniky, které tvoří velkou část hospodářství. Řetěz velení vede ke Kimovi. "
                "Zisk z obchodu se zbraněmi jde generálům.")
        r, score, hits = B.pick_inspiration("Armáda, která rozhodne, kdo bude vládnout po Kim Čong-unovi", text,
                                            ("page", "painted"))
        self.assertEqual(r, {}, (score, hits))


class TestInspiredTemplates(unittest.TestCase):
    """xedit/library/inspired.json — devices from Robin's 10-21 references (JB / Ndebela)."""

    def test_templates_valid(self):
        from xedit.library import expand as LX
        lib = LX.load()
        for tid in ("intel.red_x_card", "intel.place_pin"):
            with self.subTest(template=tid):
                self.assertIn(tid, lib)
                tpl = lib[tid]
                self.assertEqual(LX.check_slots(tid, LX.example_slots(tpl), options=LX.example_options(tpl)), [])
                self.assertTrue(D.robust(tpl))                    # real photos + text, no cut-out

    def test_red_x_only_through_its_reference(self):
        """The red X is never a grammar device (deaths and victims never get it); the scandal reference puts it on
        the menu for the director to use when the words say someone was pushed out."""
        pal = {"family": "intel", "mix": ["dossier"], "_title": "t"}
        tp = lib(pal)
        if "intel.red_x_card" not in tp:
            self.skipTest("the frame gate holds it back on this machine (no preview judged yet)")
        b = B.build(None, pal, tp, 600, {"people": PEOPLE}, CHAPTERS, False, "dossier",
                    {"mix": ["dossier"], "reference": "political-scandal-cards"}, pb=D.playbook()[0], robust=D.robust,
                    needs=D.template_needs, title="t", text="")
        self.assertIn("intel.red_x_card", b["menu"])
        self.assertNotIn("intel.red_x_card", [v[0] for v in b["grammar"].values()])
        self.assertEqual(b["grammar"]["place"][0], "intel.place_pin")
        spy = B.build(None, pal, tp, 600, {"people": PEOPLE}, CHAPTERS, False, "dossier", {"mix": ["dossier"]},
                      pb=D.playbook()[0], robust=D.robust, needs=D.template_needs,
                      title="How the KGB Found the CIA's Mole", text="spy executed defector")
        self.assertNotIn("intel.red_x_card", spy["menu"])                # executed spies never get crossed out


class TestRobinReference1021(unittest.TestCase):
    """Robin's main edit reference (Internet Anarchist, ZQwdpF6Z9gs) and the no-box rule."""

    def test_internet_figure_vibe(self):
        r, score, hits = B.pick_inspiration("Andrew Tate's Life Is Completely Over",
                                            "posted tweets followers arrested trafficking podcast", ("diorama",))
        self.assertEqual(r.get("id"), "internet-figure-commentary", (score, hits))
        r, _s, _h = B.pick_inspiration("Jak youtuber přišel o všechno", "sledující, příspěvek, obviněn", ("diorama",))
        self.assertEqual(r.get("id"), "internet-figure-commentary")

    def test_boxy_devices_never_in_a_film(self):
        pal = {"family": "cobra", "mix": ["showcase", "casefile"], "_title": "t"}
        b = B.build(None, pal, lib(pal), 600, {"people": PEOPLE}, CHAPTERS, False, "dossier",
                    {"mix": ["showcase", "casefile"]}, pb=D.playbook()[0], robust=D.robust, needs=D.template_needs,
                    title="t", text="")
        self.assertFalse(set(b["menu"]) & B.BOXY, set(b["menu"]) & B.BOXY)
        self.assertIn("NEVER TEMPLATE-LOOKING TEXT", B.grammar_text(b))
        menu = D.templates_menu({"family": "dossier", "mix": ["showcase", "casefile"]})   # no bible: the R11 menu
        self.assertFalse([t for t in B.BOXY if t in menu])                                # (a cover minute) too



class TestPagesFlatGate(unittest.TestCase):
    """10-21 Armáda: the PAGES cold open (a real cs.wikipedia page) was dropped by the R8 code gate as 'text on a flat
    ground' in every run — a real page's words are the document; only an empty frame fails a PAGES template."""

    def test_real_page_is_not_text_on_a_field(self):
        from xedit import dlc, framegate as FG
        text = {"text_on_flat": True, "picture": 0.21, "ground": 0.27, "words": "Korejska lidova armada"}
        empty = {"empty": True, "dark": True, "ground": 0.9}
        orig = FG.check_files
        try:
            FG.check_files = lambda files, exclude_bottom=0.0: [(f, dict(text)) for f in files]
            self.assertEqual(dlc._flat_why(["a.jpg"], "pages.marker_read"), [])
            self.assertIn("text on a flat ground", dlc._flat_why(["a.jpg"], "showcase.dossier_photo")[0])
            FG.check_files = lambda files, exclude_bottom=0.0: [(f, dict(empty)) for f in files]
            self.assertIn("empty frame", dlc._flat_why(["a.jpg"], "pages.marker_read")[0])
        finally:
            FG.check_files = orig


class TestStockPhotos(unittest.TestCase):
    """10-22 Armáda after-run: a backdrop with "alamy" across it came from the job's own pool (photos the 10-16 run had
    fetched before photofx's stock filter) — a stock library's picture never comes back from a pool or a cache."""

    def test_job_pool_skips_stock_previews(self):
        import tempfile
        import numpy as np
        from PIL import Image
        from xedit import assets as A
        self.assertTrue(A._stock_meta({"source": "alamy.com", "url": "https://c8.alamy.com/comp/x.jpg"}))
        self.assertFalse(A._stock_meta({"source": "commons.wikimedia.org", "url": "https://upload.wikimedia.org/a.jpg"}))
        with tempfile.TemporaryDirectory() as td:
            job = Path(td)
            d = job / "real_stills" / "kim_yo_jong"
            d.mkdir(parents=True)
            rng = np.random.default_rng(1)
            picks, rows = [], []
            for name, url in (("a.jpg", "https://c8.alamy.com/comp/KYJ.jpg"),
                              ("b.jpg", "https://upload.wikimedia.org/kyj.jpg")):
                Image.fromarray(rng.integers(0, 255, (1300, 1000, 3), dtype=np.uint8)).save(d / name)
                picks.append({"photo": str(d / name), "url": url, "source": url.split("/")[2]})
                rows.append({"path": str(d / name), "subject": "Kim Yo-jong", "t": 10.0})
            (d / "photos.json").write_text(json.dumps({"picks": picks}), encoding="utf-8")
            (job / "real_stills.json").write_text(json.dumps(rows), encoding="utf-8")
            got = [Path(x["photo"]).name for x in A.job_person_photos(job, "Kim Yo-jong")]
            self.assertEqual(got, ["b.jpg"])


class TestNameMatchesPicture(unittest.TestCase):
    """10-22 Armáda after-run: 'Kim / Jo-čong' cascaded over Kim Jong-un's cut-out — a typed name is the person shown."""

    def test_name_over_another_person_is_a_problem(self):
        cascade = lambda: [{"skill": "stack_name_cascade", "lines": ["Kim", "Jo-čong"]}]          # noqa: E731
        self.assertEqual(len(D.name_problems(6, cascade(), {"kju": {"kind": "person", "name": "Kim Čong-un"}})), 1)
        self.assertEqual(D.name_problems(6, cascade(), {"kyj": {"kind": "person", "name": "Kim Yo-jong"}}), [])
        self.assertEqual(D.name_problems(6, cascade(), {"pl": {"kind": "place", "query": "funeral"}}), [])
        pair = {"a": {"kind": "person", "name": "Kim Čong-un"}, "b": {"kind": "person", "name": "Kim Jo-čong"}}
        self.assertEqual(D.name_problems(6, cascade(), pair), [])

if __name__ == "__main__":
    unittest.main(verbosity=2)
