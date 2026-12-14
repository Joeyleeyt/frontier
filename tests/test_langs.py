"""One language per video (Robin 10-16): langs.py, and where the engine, the app and the composer use it.

A Polish title made from the Home composer (Documentary + ✨ AI Style) came out as English narration with Czech and
German bits: the composer sent no language, the ✨ look was a copy of documentary.json ("English"), and Claude Code saw
Robin's Czech e-mail. These checks pin the fix:

- langs.detect: the language of a title (alphabet, the letters one language has, short common words) — high / low /
  unsure; a title of names alone is unsure; a whole script is always clear; Slovak is never Czech;
- langs.resolve: a pasted script > your pick > the title (high) > the style's own language > English;
- the engine: set_language → STYLE_LANGUAGE and every _lang_prompt; job/language.json for every later reader (the
  timeline editor, a folder inside the job); the script as the contradiction check; Claude Code's system prompt names
  the language only while a video is made; the thumbnail headline names it;
- the cache: a job made in another language before is made again (run_custom forces it; generate_script never reuses
  a script written in another language, a legacy job without language.json included);
- the app: /api/run resolves each title's own language; _run_spec sets OR removes FRONTIER_LANGUAGE and passes
  language= to run_custom; the composer's /api/studio/lang answers the same;
- the narrator: a native voice for a video in another language than its channel's (voices.narrator_for / speak_in),
  your pick kept, a language with no narrator said;
- the prompts that write words for the screen name the language: the director, vox cards, photofx labels, headlines
  (pages only in the video's language or English);
- the composer sends `language` in both payloads and forgets the pick after Send.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_langs -v

Safe by construction: no Claude, no API, no network, no ffmpeg, no browser. .env is NOT loaded; every job folder lives
in a temporary folder (LANGS_TEST_TMP picks it), removed at the end. app.py is loaded with its heavy modules stubbed (as
tests.test_tokens_ui does). The JS checks run only when `node` is on PATH.
"""
import contextlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_OWN_SCRATCH = not os.environ.get("LANGS_TEST_TMP")
_SCRATCH = Path(os.environ.get("LANGS_TEST_TMP") or tempfile.mkdtemp(prefix="langs_test_"))
_SCRATCH.mkdir(parents=True, exist_ok=True)

# before make_video is imported: no .env (keys, an external FRONTIER_OUTPUT), nothing under ~/.frontier
import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ.setdefault("FRONTIER_OUTPUT", str(_SCRATCH / "output"))
os.environ.setdefault("FRONTIER_CLAUDE_SLOT_DIR", str(_SCRATCH / "claude_slots"))
os.environ.setdefault("FRONTIER_RENDER_LOCK", str(_SCRATCH / "heavy.lock"))
os.environ.setdefault("FRONTIER_LLM_CACHE_DIR", str(_SCRATCH / "llm_cache"))
os.environ.pop("FRONTIER_LANGUAGE", None)
os.environ.pop("FORCE_ENGLISH", None)
sys.path.insert(0, str(ROOT))

import langs  # noqa: E402
import make_video as mv  # noqa: E402
import motion  # noqa: E402
import styles  # noqa: E402
import voices  # noqa: E402

styles.apply_to_engine(mv, motion)

PL_TITLE = "Niemieckie miasto wewnątrz Korei Północnej: sekret Hamhungu"
PL_TEXT = ("W 1953 roku Hamhung był ruiną. Amerykańskie bombowce zrównały miasto z ziemią, a ludzie mieszkali w "
           "ziemiankach. Wtedy przyjechali Niemcy z NRD – inżynierowie, architekci i robotnicy. Przez osiem lat "
           "budowali nowe miasto: szerokie ulice, bloki mieszkalne i fabryki. Erich Honecker i Kim Il Sung podpisali "
           "umowę, która miała pokazać światu przyjaźń socjalistycznych narodów. ")
EN_TEXT = ("In 1953 Hamhung was a ruin. American bombers had levelled the city, and people lived in dugouts. Then the "
           "East Germans came: engineers, architects and workers. For eight years they built a new city, with wide "
           "streets, apartment blocks and factories. Inés García Vázquez, a Spanish historian, calls it the most "
           "ambitious project of socialist friendship. Škoda trucks drove through Hamhung's streets. ")
SK_TEXT = ("V roku 1953 bol Hamhung v troskách. Americké bombardéry zrovnali mesto so zemou a ľudia žili v "
           "zemľankách. Vtedy prišli Nemci z NDR – inžinieri, architekti a robotníci. Osem rokov stavali nové mesto: "
           "široké ulice, obytné domy a továrne. Erich Honecker a Kim Ir-sen podpísali zmluvu, ktorá mala svetu "
           "ukázať priateľstvo socialistických národov. ")
CS_TEXT = ("V roce 1953 byl Hamhung v troskách. Americké bombardéry srovnaly město se zemí a lidé žili v zemljankách. "
           "Tehdy přijeli Němci z NDR – inženýři, architekti a dělníci. Osm let stavěli nové město: široké ulice, "
           "obytné domy a továrny. Erich Honecker a Kim Ir-sen podepsali smlouvu, která měla světu ukázat přátelství "
           "socialistických národů. ")


def tearDownModule():
    if _OWN_SCRATCH:
        shutil.rmtree(_SCRATCH, ignore_errors=True)


_N = [0]


def _job(name: str = "job", lang: str = "", script: str = "") -> Path:
    _N[0] += 1
    job = _SCRATCH / f"{name}-{_N[0]}"
    job.mkdir(parents=True, exist_ok=True)
    (job / "title.txt").write_text("A video\n1 minutes\n", encoding="utf-8")
    if lang:
        (job / mv.LANGUAGE_FILE).write_text(json.dumps({"name": lang, "code": langs.code(lang)}), encoding="utf-8")
    if script:
        (job / "script.txt").write_text(script, encoding="utf-8")
    return job


class _RunLang(unittest.TestCase):
    """Every test starts and ends with no run language and no FRONTIER_LANGUAGE."""

    def setUp(self):
        self._lang = dict(mv._RUN_LANG)
        mv.set_language("")
        os.environ.pop("FRONTIER_LANGUAGE", None)

    def tearDown(self):
        mv._RUN_LANG.clear()
        mv._RUN_LANG.update(self._lang)
        os.environ.pop("FRONTIER_LANGUAGE", None)
        voices.release(mv)


# ── detection ──────────────────────────────────────────────────────────────────────────────────────────────────────

TITLES = [
    ("pl", PL_TITLE), ("pl", "Niemieckie miasto w Korei Polnocnej"), ("pl", "Jesteś pilotem"),
    ("pl", "Co Korea Północna mówi swoim dzieciom o Ameryce"), ("pl", "Dlaczego Stalin bał się tego pokoju"),
    ("cs", "Země, která v noci mizí"), ("cs", "Proč Severní Korea nemá internet"),
    ("cs", "Jak bohatý je doopravdy Kim Čong-un"),
    ("sk", "Prečo Severná Kórea nemá internet"), ("sk", "Tajomstvo nemeckého mesta v Severnej Kórei"),
    ("de", "Die deutsche Stadt in Nordkorea"), ("de", "Du wurdest als Kim geboren"),
    ("de", "Warum Nordkorea kein Internet hat"),
    ("en", "The German City Inside North Korea"), ("en", "How North Korea Built a German City"),
    ("en", "Why 300 People Die on Everest"),
    ("es", "La ciudad alemana dentro de Corea del Norte"), ("es", "¿Por qué Corea del Norte no tiene internet?"),
    ("fr", "La ville allemande au cœur de la Corée du Nord"), ("fr", "Pourquoi la Corée du Nord n'a pas d'internet"),
    ("it", "La città tedesca dentro la Corea del Nord"), ("it", "Perché la Corea del Nord non ha internet"),
    ("pt", "A cidade alemã dentro da Coreia do Norte"), ("pt", "Por que a Coreia do Norte não tem internet"),
    ("nl", "Hoe Noord-Korea een Duitse stad bouwde"), ("nl", "Waarom Noord-Korea geen internet heeft"),
    ("sv", "Hur Nordkorea byggde en tysk stad"), ("sv", "Varför Nordkorea inte har internet"),
    ("tr", "Kuzey Kore'nin içindeki Alman şehri"), ("tr", "Kuzey Kore neden internet yok"),
    ("ru", "Немецкий город внутри Северной Кореи"), ("uk", "Німецьке місто всередині Північної Кореї"),
]


class DetectTests(unittest.TestCase):
    def test_titles(self):
        for want, title in TITLES:
            with self.subTest(title=title):
                d = langs.detect(title)
                self.assertEqual((d["code"], d["confidence"]), (want, "high"), d)
                self.assertEqual(d["name"], langs.LANGS[want][0])

    def test_names_alone_are_unsure(self):
        for t in ("Hamhung", "Kim Jong Un", "NK 2026", "", "1953", "Pokémon"):
            with self.subTest(title=t):
                d = langs.detect(t)
                self.assertEqual((d["code"], d["confidence"]), ("", "unsure"), d)

    def test_a_script_is_always_clear(self):
        for want, text in (("pl", PL_TEXT), ("en", EN_TEXT), ("sk", SK_TEXT), ("cs", CS_TEXT)):
            with self.subTest(lang=want):
                d = langs.detect(text * 3)
                self.assertEqual((d["code"], d["confidence"]), (want, "high"))

    def test_english_with_foreign_names_stays_english(self):
        d = langs.detect(EN_TEXT)
        self.assertEqual(d["code"], "en")

    def test_other_alphabets(self):
        for want, t in (("ja", "北朝鮮の中のドイツの町"), ("zh", "朝鲜境内的德国城市"), ("ko", "북한 안의 독일 도시"),
                        ("el", "Η γερμανική πόλη μέσα στη Βόρεια Κορέα"), ("ar", "المدينة الألمانية داخل كوريا الشمالية"),
                        ("bg", "Българският град в Северна Корея, който изчезна"), ("ru", "Почему Северная Корея")):
            with self.subTest(lang=want):
                self.assertEqual(langs.detect(t)["code"], want)

    def test_names_codes_and_natives(self):
        for raw, code in (("Polish", "pl"), ("polski", "pl"), ("pl-PL", "pl"), ("pl_PL", "pl"), ("CZECH (čeština)", "cs"),
                          ("Czech (čeština)", "cs"), ("cz", "cs"), ("Deutsch", "de"), ("Español", "es"), ("nb", "no"),
                          ("Русский", "ru"), ("auto", ""), ("", ""), ("Klingon", "")):
            with self.subTest(raw=raw):
                self.assertEqual(langs.code(raw), code)
        self.assertEqual(langs.name("pl"), "Polish")
        self.assertEqual(langs.native("Polish"), "Polski")
        # the English names are the ones the rest of Frontier already uses
        import ideation
        for c, (en, _nat, _t) in langs.LANGS.items():
            if c in ideation.LANGUAGES:
                self.assertEqual(ideation.LANGUAGES[c], en)
        for key in mv.LANG_WPM:
            self.assertTrue(langs.code(key), key)

    def test_options_for_the_composer(self):
        rows = langs.options()
        self.assertEqual(rows[0]["code"], "en")
        tiers = [r["tier"] for r in rows]
        self.assertEqual(tiers, sorted(tiers, key=langs.TIERS.index))
        self.assertTrue(all(r["native"] and r["name"] for r in rows))


class ResolveTests(unittest.TestCase):
    def test_order(self):
        r = langs.resolve(PL_TITLE, "", "", "English")                     # Documentary + a Polish title
        self.assertEqual((r["name"], r["source"]), ("Polish", "title"))
        r = langs.resolve(PL_TITLE, "auto", "", "English")
        self.assertEqual((r["name"], r["source"]), ("Polish", "title"))
        r = langs.resolve(PL_TITLE, "en", "", "English")                   # your pick wins over the title
        self.assertEqual((r["name"], r["source"]), ("English", "chosen"))
        r = langs.resolve("Hamhung", "", "", "Polish")                     # a Polish channel + a name
        self.assertEqual((r["name"], r["source"]), ("Polish", "style"))
        r = langs.resolve("The German City Inside North Korea", "", "", "Polish")
        self.assertEqual((r["name"], r["source"]), ("English", "title"))
        r = langs.resolve("Hamhung", "", "", "")
        self.assertEqual((r["name"], r["source"]), ("English", "default"))

    def test_a_pasted_script_is_what_is_spoken(self):
        r = langs.resolve("The German City", "English", PL_TEXT, "English")
        self.assertEqual((r["name"], r["source"]), ("Polish", "script"))
        r = langs.resolve(PL_TITLE, "", "Krótki tekst.", "English")        # too short to tell: the title decides
        self.assertEqual((r["name"], r["source"]), ("Polish", "title"))

    def test_auto_never_picks_a_language_without_fonts(self):
        r = langs.resolve("北朝鮮の中のドイツの町", "", "", "English")
        self.assertEqual((r["name"], r["source"]), ("English", "style"))
        self.assertEqual(r["detected"]["code"], "ja")

    def test_an_unknown_pick_is_kept(self):
        r = langs.resolve("Hamhung", "Swahili", "", "English")
        self.assertEqual((r["name"], r["source"], r["code"]), ("Swahili", "chosen", ""))

    def test_the_sentences(self):
        line = langs.system_line("Polish")
        self.assertIn("is in Polish", line)
        self.assertIn("e-mail", line)
        self.assertEqual(langs.system_line(""), "")
        self.assertIn("translated into Czech", langs.screen_line("CZECH (čeština)"))


# ── the engine ─────────────────────────────────────────────────────────────────────────────────────────────────────

class EngineTests(_RunLang):
    def test_the_run_language_reaches_every_prompt_and_goes_after(self):
        self.assertEqual(mv.STYLE_LANGUAGE.get("documentary"), "English")
        mv.set_language("Polish", "title")
        self.assertEqual(mv.STYLE_LANGUAGE.get("documentary"), "Polish")
        self.assertEqual(mv.STYLE_LANGUAGE["documentary"], "Polish")
        self.assertEqual(dict.get(mv.STYLE_LANGUAGE, "documentary"), "English")       # the style's own, untouched
        self.assertIn("write your entire output in Polish", mv._lang_prompt("x", "documentary"))
        self.assertEqual(mv._run_lang("documentary"), "polish")                     # the length session's sizing

        @mv._keeps_run_language
        def run():
            mv.set_language("German")
            return mv.STYLE_LANGUAGE.get("documentary")
        self.assertEqual(run(), "German")
        self.assertEqual(mv.STYLE_LANGUAGE.get("documentary"), "Polish")           # put back after the run

    def test_the_job_file_wins_for_later_readers(self):
        job = _job(lang="Czech")
        mv.set_language("Polish")                                                  # another video renders now
        self.assertEqual(mv._job_language(job, "documentary"), "Czech")           # the timeline editor's case
        self.assertEqual(mv._job_language(job / "vox_scenes" / "m00", "documentary"), "Czech")
        mv.set_language("")
        self.assertEqual(mv.video_language("documentary", _job()), "English")

    def test_run_spec_language_of_an_older_job(self):
        job = _job()
        (job / "run_spec.json").write_text(json.dumps({"language": "German"}), encoding="utf-8")
        self.assertEqual(mv.video_language("documentary", job), "German")

    def test_the_script_is_the_contradiction_check(self):
        job = _job(script=SK_TEXT * 2)                                             # documentary says English
        got = mv._job_language(job, "documentary")
        self.assertEqual(got, "Slovak")                                            # was "CZECH (čeština)"
        self.assertNotIn("CZECH", got.upper())
        job = _job(lang="Polish", script=PL_TEXT * 2)
        self.assertEqual(mv._job_language(job, "documentary"), "Polish")

    def test_claude_code_hears_the_language_only_while_a_video_is_made(self):
        self.assertEqual(mv._cc_system_args(""), ["--system-prompt", mv.CC_SYSTEM])
        mv.set_language("Polish")
        args = mv._cc_system_args("")
        text = Path(args[1]).read_text(encoding="utf-8") if args[0] == "--system-prompt-file" else args[1]
        self.assertTrue(text.startswith(mv.CC_SYSTEM))
        self.assertIn(langs.system_line("Polish"), text)
        self.assertIn("e-mail address", text)
        mv.set_language("")
        os.environ["FRONTIER_LANGUAGE"] = "German"                                 # Ideation's cloud path
        args = mv._cc_system_args("RULES")
        text = Path(args[1]).read_text(encoding="utf-8") if args[0] == "--system-prompt-file" else args[1]
        self.assertIn("is in German", text)
        self.assertTrue(text.endswith("\n\nRULES"))

    def test_the_thumbnail_headline_names_the_language(self):
        job = _job(lang="Polish")
        asked = []
        with mock.patch.object(mv, "claude", lambda prompt, *a, **k: asked.append(prompt) or
                               '{"headline": "SEKRET", "prompt": "a city"}'), \
                mock.patch.object(mv, "image_gen", mock.Mock(side_effect=RuntimeError("no pictures in a test"))):
            out = mv.make_thumbnail(PL_TITLE, job, True, 1, "documentary")
        self.assertEqual(out, [])
        self.assertTrue(asked)
        self.assertIn("Written in Polish", asked[0])
        self.assertNotIn("[INSERT LANGUAGE HERE]", asked[0])


# ── the cache: a job made in another language before ───────────────────────────────────────────────────────────────

class CacheTests(_RunLang):
    def test_the_job_file_says_what_changed(self):
        job = _job(lang="English")
        self.assertEqual(mv._write_job_language(job, {"name": "Polish", "code": "pl", "source": "title"}), "English")
        self.assertEqual(json.loads((job / mv.LANGUAGE_FILE).read_text(encoding="utf-8"))["name"], "Polish")
        self.assertEqual(mv._write_job_language(job, {"name": "Polish", "code": "pl", "source": "chosen"}), "")
        legacy = _job(script=EN_TEXT * 2)                                          # before language.json
        self.assertEqual(mv._write_job_language(legacy, {"name": "Polish", "code": "pl"}), "English")
        fresh = _job()
        self.assertEqual(mv._write_job_language(fresh, {"name": "Polish", "code": "pl"}), "")

    def _run_custom(self, title, job, **kw):
        seen = {}

        def pipeline(*a, **k):
            seen.update(k, lang_now=mv._RUN_LANG.get("name"), file=json.loads(
                (job / mv.LANGUAGE_FILE).read_text(encoding="utf-8")))
            return job / "video.mp4"

        def thumb(title_, job_, force, n, style):
            seen["thumb_file"] = json.loads((job_ / mv.LANGUAGE_FILE).read_text(encoding="utf-8"))["name"]
            seen["thumb_force"] = force
            return []
        with mock.patch.object(mv, "job_dir", lambda t, s="": job), \
                mock.patch.object(mv, "_pick_variant", lambda style, *a, **k: style), \
                mock.patch.object(mv, "make_thumbnail", thumb), \
                mock.patch.object(mv, "run_pipeline", pipeline), \
                mock.patch.object(mv, "_unpublish", lambda *a, **k: None):
            mv.run_custom(title, 5, steps=["video", "thumbnail"], style="documentary", **kw)
        return seen

    def test_a_language_change_makes_everything_again(self):
        job = _job(lang="English", script=EN_TEXT * 2)
        seen = self._run_custom(PL_TITLE, job, language="Polish")                  # as /api/run resolved the title
        self.assertTrue(seen["force"])
        self.assertTrue(seen["thumb_force"])
        self.assertEqual(seen["language"], "Polish")
        self.assertEqual(seen["lang_now"], "Polish")
        self.assertEqual(seen["thumb_file"], "Polish")                             # written before the thumbnail
        self.assertEqual(mv._RUN_LANG.get("name"), "")                             # and gone after the run

    def test_the_same_language_keeps_the_cache(self):
        job = _job(lang="Polish", script=PL_TEXT * 2)
        seen = self._run_custom(PL_TITLE, job)
        self.assertFalse(seen["force"])
        seen = self._run_custom("Hamhung", _job(lang="Polish"), language="Polish")
        self.assertFalse(seen["force"])
        self.assertEqual(seen["file"]["source"], "chosen")

    def test_the_hamhung_job_on_the_mac_mini(self):
        job = _job(script=EN_TEXT * 2)                                             # no language.json, English script
        seen = self._run_custom(PL_TITLE, job, language="Polish")                  # Home → /api/run: Auto = Polish
        self.assertTrue(seen["force"])
        self.assertEqual(seen["file"]["name"], "Polish")

    def test_a_rerender_asks_nothing_and_keeps_the_videos_language(self):
        job = _job(lang="English", script=EN_TEXT * 2)                             # made in English by your pick
        seen = self._run_custom(PL_TITLE, job)                                     # rerender_timeline.py, the CLI
        self.assertFalse(seen["force"])
        self.assertEqual((seen["language"], seen["file"]["source"]), ("English", "job"))
        legacy = _job(script=EN_TEXT * 2)                                          # before language.json
        seen = self._run_custom(PL_TITLE, legacy, language="auto")
        self.assertFalse(seen["force"])
        self.assertEqual(seen["language"], "English")
        fresh = _job()                                                             # a new video: Auto
        self.assertEqual(self._run_custom(PL_TITLE, fresh)["language"], "Polish")

    def test_generate_script_never_reuses_another_language(self):
        job = _job(lang="Polish", script=EN_TEXT * 4)
        (job / "audio.mp3").write_bytes(b"x")
        with self.assertRaises(SystemExit):                    # it went on to write a new one ("zz-none" stops it)
            mv.generate_script("Tytuł", 1, job, False, style="zz-none")
        self.assertFalse((job / "audio.mp3").exists())
        job = _job(lang="Polish", script=PL_TEXT * 4)
        with mock.patch.object(mv, "_factchecked", lambda j, s, *a, **k: s), \
                mock.patch.object(mv, "_script_chapters", lambda j, s: s), \
                mock.patch.object(mv, "_v6_beats", lambda j, st, s: s):
            self.assertEqual(mv.generate_script("Tytuł", 1, job, False, style="zz-none"), PL_TEXT * 4)
        pasted = _job(lang="Polish", script=EN_TEXT * 4)
        (pasted / "script.pasted").write_text("1", encoding="utf-8")               # a pasted script is the script
        with mock.patch.object(mv, "_factchecked", lambda j, s, *a, **k: s), \
                mock.patch.object(mv, "_script_chapters", lambda j, s: s), \
                mock.patch.object(mv, "_v6_beats", lambda j, st, s: s):
            self.assertEqual(mv.generate_script("Tytuł", 1, pasted, False, style="zz-none"), EN_TEXT * 4)

    def test_your_own_recording_decides(self):
        job = _job(lang="English")
        mv.set_language("English", "title")
        mv._language_heard(PL_TEXT * 2, job, "documentary")
        self.assertEqual(mv._RUN_LANG["name"], "Polish")
        self.assertEqual(json.loads((job / mv.LANGUAGE_FILE).read_text(encoding="utf-8"))["source"], "voiceover")


# ── the ✨ look and the narrator ───────────────────────────────────────────────────────────────────────────────────

JON = {"provider": "algrow", "engine": "elevenlabs", "model": "eleven_multilingual_v2", "voice_id": "MFZUKuGQUsGJPQjTS4wC",
       "voice_name": "Jon — Warm & Grounded Storyteller", "wavespeed_voice": "Brian", "gender": "male"}


def _engine(style="zz-doc", **st):
    info = {style: dict({"language": "English", "voice": dict(JON)}, **st), "zz-doc": {"language": "English",
                                                                                     "voice": dict(JON)}}
    return types.SimpleNamespace(STYLE_INFO=info, STYLE_VOICE={style: JON["voice_id"]},
                                 STYLE_VOICE_PROVIDER={style: "algrow"}, STYLE_VOICE_MODEL={},
                                 STYLE_VOICE_CHUNK={}, STYLE_VOICE_ENGINE={style: "elevenlabs"})


class NarratorTests(unittest.TestCase):
    def setUp(self):
        self._p = mock.patch.object(voices, "picks", lambda: {})
        self._p.start()

    def tearDown(self):
        self._p.stop()
        voices.release()

    def test_a_native_narrator_for_another_language(self):
        r = voices.narrator_for("zz-doc", {"language": "English", "voice": dict(JON)}, "Polish")
        self.assertTrue(r["native"])
        self.assertEqual(r["name"], "Piotr")
        self.assertEqual(r["swap"]["voice_id"], voices.NARRATORS["pl"]["voice_id"])
        self.assertEqual(r["swap"]["model"], "eleven_multilingual_v2")             # the channel's model and service
        self.assertEqual(r["swap"]["provider"], "algrow")
        self.assertIn("instead of Jon", r["why"])

    def test_an_english_video_in_a_polish_channel(self):
        piotr = {"provider": "ai33", "engine": "elevenlabs", "voice_id": voices.NARRATORS["pl"]["voice_id"],
                 "voice_name": "Piotr — Engaging, Reassuring Storyteller"}
        r = voices.narrator_for("zz-pl", {"language": "Polish", "voice": piotr}, "English")
        self.assertEqual((r["name"], r["swap"]["voice_id"], r["swap"]["provider"]),
                         ("Jon", JON["voice_id"], "ai33"))                         # on the channel's own service

    def test_the_channels_own_language_keeps_its_voice(self):
        r = voices.narrator_for("zz-doc", {"language": "English", "voice": dict(JON)}, "English")
        self.assertIsNone(r["swap"])
        self.assertEqual(r["why"], "")

    def test_no_narrator_is_said(self):
        r = voices.narrator_for("zz-doc", {"language": "English", "voice": dict(JON)}, "Spanish")
        self.assertIs(r["native"], False)
        self.assertIsNone(r["swap"])
        self.assertIn("no native Spanish voice", r["why"])

    def test_your_pick_reads_it_and_a_language_pick_wins(self):
        with mock.patch.object(voices, "picks", lambda: {"zz-doc": {"provider": "algrow", "voice_id": "abcdefghijklmnopqrst"}}):
            r = voices.narrator_for("zz-doc", {"language": "English", "voice": dict(JON)}, "Polish")
            self.assertIsNone(r["native"])
            self.assertIsNone(r["swap"])
            self.assertIn("pick a Polish voice", r["why"])
        lp = {"provider": "elevenlabs", "voice_id": "PolishVoiceId1234567", "voice_name": "Ola — Calm"}
        with mock.patch.object(voices, "picks", lambda: {"zz-doc@pl": lp}):
            r = voices.narrator_for("zz-doc", {"language": "English", "voice": dict(JON)}, "Polish")
            self.assertEqual((r["name"], r["swap"]["voice_id"]), ("Ola", "PolishVoiceId1234567"))

    def test_an_auto_look_is_judged_by_its_channel(self):
        st = {"auto": {"base": "zz-doc"}, "variant_of": "zz-doc", "language": "Polish", "voice": dict(JON)}
        r = voices.narrator_for("auto-x", st, "Polish", {"zz-doc": {"language": "English"}})
        self.assertEqual(r["name"], "Piotr")

    def test_speak_in_lays_it_over_reloads_and_release_puts_it_back(self):
        eng = _engine()
        msg = voices.speak_in(eng, "zz-doc", "Polish")
        self.assertIn("Piotr", msg)
        self.assertEqual(eng.STYLE_VOICE["zz-doc"], voices.NARRATORS["pl"]["voice_id"])
        self.assertEqual(eng.STYLE_INFO["zz-doc"]["voice"]["voice_id"], voices.NARRATORS["pl"]["voice_id"])
        reloaded = {"zz-doc": {"language": "English", "voice": dict(JON)}}
        voices.overlay(reloaded)                                                   # /api/channels mid-render
        self.assertEqual(reloaded["zz-doc"]["voice"]["voice_id"], voices.NARRATORS["pl"]["voice_id"])
        self.assertEqual(voices.DEFAULTS["zz-doc"]["voice_id"], JON["voice_id"])  # the app still shows the channel's
        voices.release(eng)
        self.assertEqual(eng.STYLE_VOICE["zz-doc"], JON["voice_id"])
        self.assertEqual(eng.STYLE_INFO["zz-doc"]["voice"]["voice_id"], JON["voice_id"])
        voices.overlay(reloaded)
        self.assertEqual(voices.speak_in(eng, "zz-doc", "English"), "")
        self.assertEqual(eng.STYLE_VOICE["zz-doc"], JON["voice_id"])

    def test_two_videos_keep_their_own_narrators(self):
        eng = _engine()
        eng.STYLE_INFO["zz-two"] = {"language": "English", "voice": dict(JON)}
        eng.STYLE_VOICE["zz-two"] = JON["voice_id"]
        voices.speak_in(eng, "zz-doc", "Polish")
        voices.speak_in(eng, "zz-two", "German")                                   # a cloud job prepared meanwhile
        self.assertEqual(eng.STYLE_VOICE["zz-doc"], voices.NARRATORS["pl"]["voice_id"])
        self.assertEqual(eng.STYLE_VOICE["zz-two"], voices.NARRATORS["de"]["voice_id"])
        voices.release(eng, "zz-two")
        self.assertEqual(eng.STYLE_VOICE["zz-two"], JON["voice_id"])
        self.assertEqual(eng.STYLE_VOICE["zz-doc"], voices.NARRATORS["pl"]["voice_id"])
        voices.release(eng)
        self.assertEqual(eng.STYLE_VOICE["zz-doc"], JON["voice_id"])


class AutoLookTests(_RunLang):
    def test_the_auto_look_says_the_run_language(self):
        name = "auto-zz-test"
        mv.STYLE_INFO[name] = {"name": name, "auto": {"base": "documentary"}, "variant_of": "documentary",
                               "language": "English", "voice": dict(JON)}
        dict.__setitem__(mv.STYLE_LANGUAGE, name, "English")
        try:
            with mock.patch.object(voices, "picks", lambda: {}), \
                    mock.patch.object(voices, "narrators", lambda: {}):              # no swap: only the stamp
                mv.set_language("Polish", "title")
                mv._settle_run_language(name)
            self.assertEqual(mv.STYLE_INFO[name]["language"], "Polish")
            self.assertEqual(dict.get(mv.STYLE_LANGUAGE, name), "Polish")
            self.assertEqual(dict.get(mv.STYLE_LANGUAGE, "documentary"), "English")  # the channel itself untouched
        finally:
            mv.STYLE_INFO.pop(name, None)
            dict.pop(mv.STYLE_LANGUAGE, name, None)


# ── the prompts that write words for the screen ────────────────────────────────────────────────────────────────────

class PromptTests(_RunLang):
    def test_the_director(self):
        import director
        note = director.language_note("Polish")
        self.assertIn("this video is in Polish", note)
        self.assertIn('"pl" or "en"', note)
        self.assertIn("translated into Polish", note)
        job = _job(lang="Polish")
        self.assertIn("LANGUAGE: this video is in Polish", director._budget(mv, "documentary", True, 1.0, job))
        self.assertIn("LANGUAGE: this video is in Polish", director._budget(mv, "documentary", False, 2.5, job))
        rows = director.sentences("Hamhung był ruiną. Przyjechali Niemcy z NRD. Zbudowali nowe miasto. " * 4)

        class Eng:                                                                # what director._ask reads
            WPM, STYLE_INFO, _FEATURES, _STYLE_NOW = 140, {}, {}, ""

            def __init__(self, hook):
                self.calls, self._sys = [], None
                if hook:
                    self.claude_system = self._system

            @contextlib.contextmanager
            def _system(self, text):
                self._sys = text
                yield
                self._sys = None

            def log(self, *a):
                pass

            def _job_language(self, job_, style):
                return mv._job_language(job_, style)

            def _extra_block(self):
                return ""

            def _json_items(self, prompt, max_tokens=0):
                self.calls.append((prompt, self._sys))
                return []
        for hook in (True, False):                                                # the system prompt form and the one-prompt form
            e = Eng(hook)
            director._ask(e, PL_TITLE, rows, 0.0, 60.0, True, "documentary", job)
            self.assertIn("LANGUAGE: this video is in Polish", e.calls[-1][0])
            self.assertIn("in [INSERT LANGUAGE HERE]".replace("[INSERT LANGUAGE HERE]", "Polish"),
                          e.calls[-1][1] if hook else e.calls[-1][0])               # the map rules, as before

    def test_vox_cards(self):
        import vox
        job = _job(lang="Polish")
        self.assertIn("is in Polish", vox._language_ask(mv, job / "vox_scenes" / "m00", "documentary"))
        self.assertIn("_language_ask(engine, job, style)", (ROOT / "vox.py").read_text(encoding="utf-8"))

    def test_photofx_labels(self):
        import photofx
        job = _job(lang="Polish")
        srt = job / "subs.srt"
        srt.write_text("1\n00:00:01,000 --> 00:00:03,000\nKarabin Remington 700\n", encoding="utf-8")
        asked = []
        eng = types.SimpleNamespace(_parse_srt_full=mv._parse_srt_full, _job_language=mv._job_language,
                                    _STYLE_NOW="documentary", log=lambda *a: None,
                                    _json_items=lambda prompt, **k: asked.append(prompt) or [])
        cfg = {"every_s": 30.0, "gap_s": 20.0, "spotlight": True, "objects": True, "v2": {"label": "museum"}}
        photofx.plan_moments(srt, job, cfg, True, 60.0, eng)
        self.assertIn("is in Polish", asked[0])
        self.assertIn("the Polish\nway", asked[0].replace("Polish way", "Polish\nway"))
        self.assertNotIn("[INSERT LANGUAGE HERE]", asked[0])

    def test_headline_pages_in_the_video_language_or_english(self):
        import headlines
        self.assertEqual(headlines.source_lang("de", "pl"), "pl")
        self.assertEqual(headlines.source_lang("en", "pl"), "en")
        self.assertEqual(headlines.source_lang("pl", "pl"), "pl")
        self.assertEqual(headlines.source_lang("cs", "en"), "en")
        self.assertIn('"pl"', headlines.lang_rule("pl"))
        self.assertIn("Never a third language", headlines.lang_rule("pl"))
        self.assertNotIn("[INSERT", headlines.lang_rule("en"))
        self.assertIn("[INSERT LANG RULE HERE]", headlines.MOMENTS_PROMPT)
        job = _job(lang="Polish")
        (job / "headlines").mkdir()
        searched = []
        with mock.patch.object(headlines, "wikipedia", lambda q, lang="en", n=4: searched.append(lang) or []), \
                mock.patch.object(headlines, "bing_news", lambda q, lang="en", n=8: searched.append(lang) or []):
            headlines.find_pages([{"kind": "reference", "query": "Hamhung", "lang": "de"}], job, True, mv)
        self.assertEqual(searched, ["pl", "en"])                                   # never German
        self.assertIn("[INSERT LANGUAGE HERE]", headlines.PRESS_WRITE_PROMPT)
        self.assertNotIn("in English. Return", headlines.PRESS_WRITE_PROMPT)

    def test_thumbnail_and_description_prompts(self):
        import prompts
        self.assertIn("Written in [INSERT LANGUAGE HERE]", prompts.THUMBNAIL_PROMPT)
        self.assertNotIn("Every label in English", prompts.SOURCES_PROMPT)


# ── the app ────────────────────────────────────────────────────────────────────────────────────────────────────────

_APP_STUBS = ("avatar", "make_video", "motion", "features", "styles", "timeline", "voices", "shorts_api")


def _load_app(tmp: Path):
    """app.py with its heavy modules stubbed (tests.test_tokens_ui's way)."""
    import studio_api
    mvs = mock.MagicMock(name="make_video")
    mvs.OUTPUT_ROOT = tmp / "out"
    mvs.find_job.side_effect = lambda slug: None
    mvs.slugify = mv.slugify
    mvs.prompts.PROMPT_SETS = {"documentary": {}, "zz-pl": {}}
    mvs.STYLE_LANGUAGE = {"documentary": "English", "zz-pl": "Polish"}
    stubs = {n: mock.MagicMock(name=n) for n in _APP_STUBS}
    stubs["make_video"] = mvs
    stubs["studio_api"] = studio_api
    stubs["styles"].STYLES = {}
    stubs["avatar"].MAX_SECONDS = 30
    stubs["avatar"].MAX_COUNT = 6
    with mock.patch.dict(sys.modules, stubs), open(os.devnull, "w", encoding="utf-8") as devnull, \
            contextlib.redirect_stdout(devnull):
        spec = importlib.util.spec_from_file_location(f"frontier_app_langs_{id(tmp)}", str(ROOT / "app.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    mod.EXT_RUNS = tmp / "no_external_runs"
    mod._ensure_dispatcher = lambda: None
    mod._fresh_keys = lambda: []
    return mod


class AppTests(unittest.TestCase):
    def setUp(self):
        os.environ.pop("FRONTIER_LANGUAGE", None)
        self.a = _load_app(_SCRATCH / f"app-{id(self)}")
        self.c = self.a.app.test_client()

    def tearDown(self):
        os.environ.pop("FRONTIER_LANGUAGE", None)

    def _queued(self, body):
        r = self.c.post("/api/run", json=dict({"style": "documentary", "steps": ["video"]}, **body))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        specs = list(self.a.QUEUE)
        self.a.QUEUE.clear()
        return r.get_json(), specs

    def test_each_title_in_its_own_language(self):
        got, specs = self._queued({"title": f"{PL_TITLE}\nThe German City Inside North Korea\nHamhung"})
        self.assertEqual([s["language"] for s in specs], ["Polish", "English", "English"])
        self.assertEqual([s["language_source"] for s in specs], ["title", "title", "style"])
        self.assertEqual([q["language"] for q in got["queued"]], ["Polish", "English", "English"])
        self.assertEqual(self.a.JOBS[specs[0]["slug"]]["language"], "Polish")

    def test_auto_and_a_pick(self):
        _, specs = self._queued({"title": PL_TITLE, "language": "auto"})
        self.assertEqual(specs[0]["language"], "Polish")
        _, specs = self._queued({"title": PL_TITLE, "language": "en"})
        self.assertEqual((specs[0]["language"], specs[0]["language_source"]), ("English", "chosen"))
        _, specs = self._queued({"title": PL_TITLE, "language": "Polish"})          # Ideation / Workflows / Channels
        self.assertEqual(specs[0]["language"], "Polish")
        _, specs = self._queued({"title": "Hamhung", "style": "zz-pl"})
        self.assertEqual((specs[0]["language"], specs[0]["language_source"]), ("Polish", "style"))
        _, specs = self._queued({"title": "The German City", "script": PL_TEXT, "language": "en"})
        self.assertEqual((specs[0]["language"], specs[0]["language_source"]), ("Polish", "script"))

    def test_run_spec_sets_or_removes_the_environment(self):
        got = {}
        self.a.mv.run_custom = lambda *a, **k: got.update(env=os.environ.get("FRONTIER_LANGUAGE"),
                                                           lang=k.get("language"))
        _, specs = self._queued({"title": PL_TITLE})
        self.a._run_spec(specs[0])
        self.assertEqual((got["env"], got["lang"]), ("Polish", "Polish"))
        self.assertNotIn("FRONTIER_LANGUAGE", os.environ)
        os.environ["FRONTIER_LANGUAGE"] = "Czech"                                  # left over from somewhere
        spec = dict(specs[0], language="", slug="old-spec")
        self.a._run_spec(spec)
        self.assertIsNone(got["env"])                                              # never inherited
        self.assertEqual(os.environ.get("FRONTIER_LANGUAGE"), "Czech")             # and put back after

    def test_the_cloud_queue_resolves_the_same(self):
        found = self.a._languages_for([PL_TITLE, "Hamhung"], "auto", "", "documentary")
        self.assertEqual([f["name"] for f in found], ["Polish", "English"])
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        farm = src[src.index("def api_farm_queue"):src.index("def api_farm_run")]
        self.assertIn('spec["language"] = lg["name"]', farm)
        self.assertIn("FRONTIER_LANGUAGE=lg[\"name\"]", farm)
        self.assertLess(farm.index('spec["language"] = lg["name"]'), farm.index("write_script_here"))


class StudioLangTests(_RunLang):
    def setUp(self):
        super().setUp()
        import flask
        import studio_api
        self.app = flask.Flask(f"langs_{id(self)}")
        studio_api.register(self.app)
        self.c = self.app.test_client()
        self._p = mock.patch.object(voices, "picks", lambda: {})
        self._p.start()

    def tearDown(self):
        self._p.stop()
        super().tearDown()

    def test_the_pill_hears_what_the_run_will_do(self):
        r = self.c.post("/api/studio/lang", json={"title": f"{PL_TITLE}\nHamhung", "style": "documentary",
                                                   "language": "auto", "list": True}).get_json()
        self.assertEqual(r["language"], "auto")
        self.assertEqual([t["final"]["code"] for t in r["titles"]], ["pl", "en"])
        self.assertEqual([t["final"]["source"] for t in r["titles"]], ["title", "style"])
        self.assertEqual(r["titles"][0]["final"]["native"], "Polski")
        self.assertEqual(r["style"]["code"], "en")
        self.assertTrue(r["languages"] and r["languages"][0]["code"] == "en")
        if r["voice"] is not None:                                                 # documentary's own voice is English
            self.assertTrue(r["voice"]["swap"])
            self.assertEqual(r["voice"]["name"], "Piotr")
        r = self.c.get("/api/studio/lang", query_string={"title": PL_TITLE, "style": "documentary",
                                                         "language": "en"}).get_json()
        self.assertEqual((r["titles"][0]["final"]["code"], r["titles"][0]["auto"]["code"]), ("en", "pl"))
        self.assertNotIn("languages", r)
        r = self.c.post("/api/studio/lang", json={"title": "Hamhung", "style": "documentary",
                                                   "script": PL_TEXT, "language": "en"}).get_json()
        self.assertEqual(r["script"]["code"], "pl")
        self.assertEqual(r["titles"][0]["final"]["source"], "script")

    def test_a_running_video_never_changes_a_styles_own_language(self):
        mv.set_language("German")                                                  # a German video renders now
        r = self.c.get("/api/studio/lang", query_string={"title": "Hamhung", "style": "documentary"}).get_json()
        self.assertEqual(r["titles"][0]["final"]["code"], "en")


# ── the composer (studio/js) ───────────────────────────────────────────────────────────────────────────────────────

class ComposerSourceTests(unittest.TestCase):
    def setUp(self):
        self.draft = (ROOT / "studio/js/draft.js").read_text(encoding="utf-8")

    def _fn(self, name):
        i = self.draft.index(f"export function {name}(")
        return self.draft[i:self.draft.index("\n}\n", i)]

    def test_both_payloads_send_the_language(self):
        for fn in ("runPayload", "farmPayload"):
            self.assertRegex(self._fn(fn), r"language: draft\.lang \|\| 'auto'")

    def test_the_pick_goes_after_send(self):
        body = self._fn("submit")
        self.assertIn("draft.lang = ''", body)
        self.assertIn("ls.del('fs.draft.lang')", body)

    def test_the_pill_is_on_home(self):
        home = (ROOT / "studio/js/pages/home.js").read_text(encoding="utf-8")
        self.assertIn('data-pill="language"', home)
        self.assertIn("openLanguage(e.currentTarget)", home)
        pop = (ROOT / "studio/js/composer/popovers.js").read_text(encoding="utf-8")
        self.assertIn("export function openLanguage(", pop)
        self.assertIn(".lgopt", (ROOT / "studio/css/home.css").read_text(encoding="utf-8"))


_HARNESS = r"""
const noop = () => {};
const el = () => ({ addEventListener: noop, removeEventListener: noop, appendChild: noop, setAttribute: noop, style: {},
  dataset: {}, classList: { add: noop, remove: noop, toggle: noop, contains: () => false }, querySelector: () => null,
  querySelectorAll: () => [] });
globalThis.window = globalThis;
globalThis.document = { addEventListener: noop, removeEventListener: noop, getElementById: () => null,
  querySelector: () => null, querySelectorAll: () => [], createElement: el, body: el(), documentElement: el(),
  visibilityState: 'visible', hidden: false };
globalThis.matchMedia = () => ({ matches: false, addEventListener: noop });
const store = new Map();
globalThis.localStorage = { getItem: k => store.has(k) ? store.get(k) : null, setItem: (k, v) => store.set(k, String(v)),
  removeItem: k => store.delete(k), key: () => null, get length() { return store.size; } };
const sent = [];
const reply = d => ({ ok: true, status: 200, text: async () => JSON.stringify(d) });
const PL = { code: 'pl', name: 'Polish', native: 'Polski', source: 'title' };
globalThis.fetch = async (url, init) => {
  const body = init && init.body ? JSON.parse(init.body) : null;
  url = String(url);
  sent.push({ url, body });
  if (url.startsWith('/api/channels')) return reply({ channels: [{ name: 'documentary', label: 'Documentary',
    tab: 'production', features: { offered: [] } }], features: [], caps: { base: {}, features: {} } });
  if (url.startsWith('/api/run')) return reply({ queued: [{ slug: 's', title: body.title }] });
  if (url.startsWith('/api/studio/lang')) {
    const pick = body.language && body.language !== 'auto';
    const fin = pick ? { code: body.language, name: body.language, native: body.language === 'en' ? 'English' : body.language,
      source: 'chosen' } : PL;
    return reply({ language: body.language, style: { code: 'en', name: 'English', native: 'English' }, script: null,
      titles: body.title ? [{ title: body.title, detected: PL, auto: PL, final: fin }] : [], voice: null,
      languages: [{ code: 'en', name: 'English', native: 'English', tier: 'full' }, { code: 'pl', name: 'Polish',
        native: 'Polski', tier: 'full' }] });
  }
  return reply({});
};
setTimeout(() => { console.log(JSON.stringify({ timeout: true })); process.exit(2); }, 8000);
const D = await import(process.argv[2]);
const wait = ms => new Promise(r => setTimeout(r, ms));
const out = { first: D.runPayload().language, farm: D.farmPayload().language };
await D.ready();
D.set({ title: 'Niemieckie miasto wewnątrz Korei Północnej' });
await wait(450);
out.auto = D.languageInfo().label;
D.setLanguage('en');
await wait(30);
out.picked = [D.runPayload().language, D.farmPayload().language, D.languageInfo().label];
D.setLanguage('pl');
await wait(30);
await D.submit();
const run = sent.filter(s => s.url === '/api/run').pop();
out.sent = run ? run.body.language : null;
out.after = [D.draft.lang, localStorage.getItem('fs.draft.lang'), D.runPayload().language];
console.log(JSON.stringify(out));
process.exit(0);
"""


@unittest.skipUnless(shutil.which("node"), "node is not on PATH")
class ComposerBehaviourTests(unittest.TestCase):
    """draft.js itself, in node with a stubbed page and server: Auto by default, a pick in both payloads, the pick
    gone after Send."""

    def test_the_composer_sends_the_language(self):
        d = _SCRATCH / "studio-js"
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(ROOT / "studio" / "js", d, ignore=shutil.ignore_patterns("*.bak*"))
        (d / "package.json").write_text('{"type": "module"}', encoding="utf-8")
        harness = d / "harness.mjs"
        harness.write_text(_HARNESS, encoding="utf-8")
        r = subprocess.run(["node", str(harness), (d / "draft.js").as_uri()], capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout[-400:] + r.stderr[-400:])
        got = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual((got["first"], got["farm"]), ("auto", "auto"))
        self.assertEqual(got["auto"], "Auto · Polski")
        self.assertEqual(got["picked"], ["en", "en", "English"])
        self.assertEqual(got["sent"], "pl")
        self.assertEqual(got["after"], ["", None, "auto"])


@unittest.skipUnless(shutil.which("node"), "node is not on PATH")
class JsSyntaxTests(unittest.TestCase):
    def test_syntax(self):
        d = _SCRATCH / "js"
        d.mkdir(parents=True, exist_ok=True)
        for rel in ("studio/js/draft.js", "studio/js/composer/popovers.js", "studio/js/pages/home.js"):
            dst = d / (Path(rel).stem + ".mjs")
            shutil.copyfile(ROOT / rel, dst)
            r = subprocess.run(["node", "--check", str(dst)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, f"{rel}: {r.stderr[-400:]}")


if __name__ == "__main__":
    unittest.main()
