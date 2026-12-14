"""The local voice that clones a voice from a recording (Robin 10-24: "zapoj Chatterbox (MLX) do Frontieru jako druhý
lokální hlas s klonováním z nahrávky, s kontrolou slov přes whisper a opakováním kusů, které nesedí").

    /usr/bin/python3 -m unittest tests.test_local_clone -v
"""
import importlib.util
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import local_clone as lc  # noqa: E402
import local_voice as lv  # noqa: E402
import voices  # noqa: E402

TEXT = "In the spring of 1925, a man in a tailored suit walked into the finest hotel in Paris."


def heard(text):
    return [(w, i * 0.4, i * 0.4 + 0.3) for i, w in enumerate(text.split())]


def write_wav(path, secs=2.0, sr=24000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"\0\0" * int(secs * sr))


class Engine:
    def __init__(self, local_voice=""):
        self.STYLE_INFO = {"doc": {"voice": {"local_voice": local_voice}}}
        self._RUN_LANG = {"code": "en"}
        self.log = lambda *a, **k: None


class WordCheckTest(unittest.TestCase):
    def test_a_clean_take_passes(self):
        self.assertTrue(lc.ok(None, TEXT, heard(TEXT)))

    def test_skipped_or_repeated_words_fail(self):
        skipped = TEXT.replace("walked into the finest hotel in", "")
        self.assertFalse(lc.ok(None, TEXT, heard(skipped)))
        stutter = TEXT.replace("a man in a tailored suit", "a man in a man in a tailored tailored suit suit")
        self.assertFalse(lc.ok(None, TEXT, heard(stutter)))

    def test_a_misread_number_fails_even_when_the_letters_match(self):
        pt = "Na primavera de 1925, um homem de terno sob medida entrou no melhor hotel de Paris e pediu a chave."
        self.assertFalse(lc.ok(None, pt, heard(pt.replace("1925", "1955"))))     # measured 10-24: 0.99 letters
        self.assertTrue(lc.numbers_ok("In 1925.", heard("In nineteen twenty-five.")))   # heard as words: not counted
        self.assertFalse(lc.numbers_ok("In spring a man came.", heard("In spring 1925 a man came.")))
        self.assertFalse(lc.numbers_ok("Im Jahr 1925 waren es dreißig Prozent.",
                                       heard("Im Jahr 1955 waren es 30 Prozent.")))

    def test_numbers_whisper_writes_its_own_way_pass(self):
        """Review 2 (10-24): 32 of the 52 styles write numbers as words, and faster-whisper splits '3,000'."""
        split = [(w, 0, 0) for w in ["They", "paid", "3", ",000", "francs.", "In", "1925,", "2", ",500", "men",
                                     "marched", "for", "12", "days."]]
        self.assertTrue(lc.numbers_ok("They paid 3,000 francs. In 1925, 2,500 men marched for 12 days.", split))
        for text, said in (("In nineteen twenty-nine, twelve thousand men marched.", "In 1929, 12 ,000 men marched."),
                           ("Dreißig Prozent der Männer.", "30 Prozent der Männer."),
                           ("It rose forty-five to fifty percent.", "It rose 45-50%."),
                           ("A fortune of 1,000,000 dollars.", "A fortune of 1 million dollars."),
                           ("The war ran 1914-1918.", "The war ran 1914 to 1918.")):
            self.assertTrue(lc.numbers_ok(text, heard(said)), text)
        en = ("In nineteen twenty-nine, a man in a tailored suit walked into the finest hotel in Paris and asked for "
              "the key to the room his father had kept for eleven years.")
        self.assertTrue(lc.ok(None, en, heard(en.replace("nineteen twenty-nine", "1929").replace("eleven", "11"))))

    def test_numbers_in_words_do_not_cost_the_letter_likeness(self):
        """Live 10-25: 'nineteen twenty-nine … eleven … twelve thousand' heard as 1929 / 11 / 12,000 came out 79-85 %
        like the script, and every take failed."""
        en = ("In nineteen twenty-nine, a man in a tailored suit walked into the finest hotel in Paris. He had kept the "
              "same room for eleven years, and he paid twelve thousand francs in cash.")
        got = en.replace("nineteen twenty-nine", "1929").replace("eleven", "11").replace("twelve thousand", "12,000")
        self.assertGreater(lc.score(None, en, heard(got))[2], 0.99)
        de = "Im Jahr 1925 verdienten dreißig Prozent der Arbeiter weniger als zweitausend Mark. Elf Jahre später."
        got = de.replace("dreißig", "30").replace("zweitausend", "2000").replace("Elf", "11")
        self.assertTrue(lc.ok(None, de, heard(got)))
        self.assertFalse(lc.numbers_ok("A man came in.", heard("A 1925 came in.")))     # a word heard as a number

    def test_whispers_own_spelling_of_a_compound_still_passes(self):
        de = "Im Frühjahr 1925 betrat ein Mann im maßgeschneiderten Anzug das feinste Hotel von Paris."
        spelt = "Im Frühjahr 1925 betrat ein Mann im maß geschneiderten Anzug das feinste Hotel von Paris."
        share, extra, chars = lc.score(None, de, heard(spelt))
        self.assertLess(share, 0.95)                    # the words differ …
        self.assertTrue(lc.ok(None, de, heard(spelt)))  # … the letters do not


class OtherScriptsTest(unittest.TestCase):
    """Review 10-24: voices_openrouter._fold keeps a-z0-9 only, so a Russian or Korean piece folded to no words and
    passed even when whisper heard nothing."""
    RU = "Весной 1925 года мужчина в элегантном костюме вошёл в лучший отель Парижа."
    KO = "1925년 봄, 맞춤 양복을 입은 한 남자가 파리 최고의 호텔로 걸어 들어갔다."

    def test_cyrillic_and_hangul_are_checked(self):
        for text in (self.RU, self.KO):
            self.assertTrue(lc.ok(None, text, heard(text)))
            self.assertFalse(lc.ok(None, text, []))                       # heard nothing
            self.assertFalse(lc.ok(None, text, heard("1925")))            # heard only the year
        self.assertFalse(lc.ok(None, self.RU, heard(self.RU.replace("в элегантном костюме вошёл в лучший", ""))))

    def test_the_engines_fold_table_still_applies(self):
        e = type("E", (), {"_FOLD_EXTRA": str.maketrans({"ß": "ss"})})()
        self.assertEqual(lc._fold("Maß,", e), "mass")
        self.assertEqual(lc._fold("Café"), "cafe")
        self.assertEqual(lc._fold("«Парижа»"), "парижа")

    def test_a_short_piece_that_repeats_its_word_fails(self):
        self.assertFalse(lc.ok(None, "Never.", heard("never never never")))


class NumberFormsTest(unittest.TestCase):
    """Review 3 (10-25): written-out forms a good take must pass with, and misreads it must not."""
    GOOD = [("In the nineteenth century, prices rose.", "In the 19th century, prices rose."),
            ("A twelve-year-old boy ran.", "A 12-year-old boy ran."),
            ("In the nineties it changed.", "In the 90s it changed."),
            ("After World War II it changed.", "After World War 2 it changed."),
            ("Fünfundzwanzig Prozent blieben.", "25 Prozent blieben."),
            ("Neunzehnhundertneunundzwanzig kam die Krise.", "1929 kam die Krise."),
            ("Sechzehn Männer und siebzehn Frauen.", "16 Männer und 17 Frauen."),
            ("Im zwanzigsten Jahrhundert.", "Im 20. Jahrhundert."),
            ("Il avait vingt-et-un ans au dix-neuvième siècle.", "Il avait 21 ans au 19e siècle."),
            ("Eram quatro, doze, treze, catorze e cinquenta.", "Eram 4, 12, 13, 14 e 50."),
            ("Er zahlte 2,5 Millionen.", "Er zahlte 2.5 Millionen."),
            ("A fortune of $2.5 million.", "A fortune of 2,500,000."),
            ("In the 1920s it changed.", "In the twenties it changed.")]
    BAD = [("A fortune of $2.5 million.", "A fortune of $25 million."),
           ("Prices rose 3.5% that year.", "Prices rose 35% that year."),
           ("In 1925 a man walked in.", "In a man walked in."),                  # the year left out
           ("He stayed for 11 years.", "He stayed for years.")]

    def test_written_out_forms_pass_and_misreads_fail(self):
        for text, got in self.GOOD:
            self.assertTrue(lc.numbers_ok(text, heard(got)), text)
        for text, got in self.BAD:
            self.assertFalse(lc.numbers_ok(text, heard(got)), text)


class SpelledNumbersTest(unittest.TestCase):
    def test_a_take_of_numbers_said_as_words_is_checked_against_either_text(self):
        pt = "Pagou 300 francos por uma noite."
        said = "Pagou trezentos francos por uma noite."
        self.assertTrue(lc.ok(None, pt, heard("Pagou 300 francos por uma noite."), said))     # whisper wrote digits
        self.assertTrue(lc.ok(None, pt, heard(said), said))                                    # … or the words
        self.assertFalse(lc.ok(None, pt, heard("Pagou 500 francos por uma noite."), said))

    @unittest.skipUnless(importlib.util.find_spec("num2words"), "num2words lives in the clone voice's own venv")
    def test_the_worker_says_numbers_as_words(self):
        import local_clone_worker as w
        self.assertEqual(w.spell("Em 1925 pagou 3,000 francos e 3,5 litros.", "pt"),
                         "Em mil novecentos e vinte e cinco pagou três mil francos e 3,5 litros.")
        self.assertEqual(w.spell("In 1925", "nl"), "In negentien honderd vijfentwintig")
        self.assertEqual(w.spell("1º de maio, a 1ª vez, 2 mulheres, 200 mil pessoas, 3 homens.", "pt"),
                         "primeiro de maio, a primeira vez, duas mulheres, duzentas mil pessoas, três homens.")
        self.assertEqual(w.spell("Em 1925 a guerra acabou.", "pt"), "Em mil novecentos e vinte e cinco a guerra acabou.")
        self.assertEqual(w.spell("Il 1° maggio 1 donna con 1 figlio.", "it"), "Il primo maggio una donna con un figlio.")
        for lang, text, said in (
                ("pt", "Fazia 40° e marcou 35°C; -20°C.", "Fazia quarenta graus e marcou trinta e cinco graus Celsius; "
                                                          "menos vinte graus Celsius."),
                ("it", "35°C, a 38° di latitudine, il 2° posto.", "trentacinque gradi, a trentotto gradi di latitudine, "
                                                                 "il secondo posto."),
                ("pt", "Durante 2 dias, 1 problema, os 2 contra 1.", "Durante dois dias, um problema, os dois contra um."),
                ("pt", "2.500.000 pessoas", "dois milhões e quinhentas mil pessoas"),
                ("it", "1 studente, 1 zio, 1 amica, 1 su 3.", "uno studente, uno zio, un'amica, uno su tre."),
                ("pt", "Em 1943, 1.500 pessoas. Foram 2.000 vítimas. Em 1500, Cabral.",
                 "Em mil novecentos e quarenta e três, mil e quinhentas pessoas. Foram duas mil vítimas. "
                 "Em mil e quinhentos, Cabral."),
                ("pt", "Às 21h30 pesava 10kg. O G7. Subiu 25%.",
                 "Às vinte e uma horas e trinta pesava dez quilos. O G sete. Subiu vinte e cinco por cento.")):
            self.assertEqual(w.spell(text, lang), said)


class CloneStoreTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(lc, "CLONES", Path(self.td.name) / "clones")
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.td.cleanup()

    def _fake_ffmpeg(self, secs):
        def run(cmd, **kw):
            if cmd[0] == "ffmpeg":
                write_wav(cmd[-1], secs)
            r = type("R", (), {"returncode": 0, "stdout": f"{secs}\n", "stderr": ""})()
            return r
        return run

    def test_consent_is_required(self):
        src = Path(self.td.name) / "me.wav"
        write_wav(src, 15)
        with self.assertRaises(lc.CloneError):
            lc.create(src, "Robin", consent=False)

    def test_a_clone_from_enough_speech_and_its_row(self):
        src = Path(self.td.name) / "me.wav"
        write_wav(src, 15)
        with mock.patch.object(lc.subprocess, "run", self._fake_ffmpeg(15.0)), \
                mock.patch.object(lc, "installed", lambda: True):
            row = lc.create(src, "Robin Sucik", consent=True, gender="male")
            self.assertTrue(row["id"].startswith("local_clone_robin_sucik_"))
            self.assertEqual(row["preview"], f"/api/voices/local-sample?id={row['id']}")
            self.assertEqual([m["id"] for m in lc.clones()], [row["id"]])
            self.assertEqual(lc.create(src, "Robin Sucik", consent=True)["id"], row["id"])   # the same: that clone
            self.assertTrue(lc.remove(row["id"]))                                           # kept, out of the list
            self.assertEqual(lc.clones(), [])
            self.assertTrue(any((lc.CLONES / ".removed").iterdir()))

    def test_too_little_speech_is_refused(self):
        src = Path(self.td.name) / "short.wav"
        write_wav(src, 3)
        with mock.patch.object(lc.subprocess, "run", self._fake_ffmpeg(3.0)):
            with self.assertRaises(lc.CloneError) as c:
                lc.create(src, "Short", consent=True)
        self.assertIn("at least", str(c.exception))

    def test_ids_never_leave_the_clones_folder(self):
        self.assertIsNone(lc.get("local_clone_../../etc"))
        self.assertIsNone(lc.get("am_michael"))


class RoutingTest(unittest.TestCase):
    def test_a_clone_reads_german_where_kokoro_cannot(self):
        e = Engine("local_clone_robin_ab12cd")
        with mock.patch.object(lc, "get", lambda vid: {"id": vid, "name": "Robin"} if lc.is_clone(vid) else None), \
                mock.patch.object(lc, "supported", lambda: True):
            self.assertTrue(lv.can_read(e, "doc", "de"))
            self.assertFalse(lv.can_read(e, "doc", "cs"))               # no Czech
            self.assertFalse(lv.can_read(e, "doc", "pl"))               # Polish: 3 takes a piece in the 10-24 test
            e._RUN_LANG["code"] = "de"
            self.assertEqual(lv.engine_voice(e, "doc"), "local_clone_robin_ab12cd")
        with mock.patch.object(lc, "get", lambda vid: {"id": vid} if lc.is_clone(vid) else None), \
                mock.patch.object(lc, "supported", lambda: False):      # an Intel Mac or Windows: Kokoro's rules
            self.assertFalse(lv.can_read(e, "doc", "de"))
        self.assertTrue(lv.can_read(Engine("local_am_michael"), "doc", "en"))
        self.assertFalse(lv.can_read(Engine("local_am_michael"), "doc", "de"))

    def test_the_clone_block_goes_to_local_clone(self):
        e = Engine("local_clone_robin_ab12cd")
        with mock.patch.object(lc, "get", lambda vid: {"id": vid}), mock.patch.object(lc, "supported", lambda: True), \
                mock.patch.object(lc, "tts_block") as tb:
            lv.tts_block(e, "Hello.", "/tmp/x.mp3", "/tmp/x.srt", "", "doc")
        tb.assert_called_once()
        self.assertEqual(tb.call_args.args[4], "local_clone_robin_ab12cd")

    def test_the_voices_page_lists_clones_under_their_own_tab(self):
        self.assertIn(["clone", "Your cloned voices"], voices.PROVIDERS["local"]["sources"])
        with mock.patch.object(lc, "library", lambda s="", g="": {"voices": [{"id": "local_clone_x"}], "more": False,
                                                                    "total": 1}):
            self.assertEqual(voices.library("local", "clone")["total"], 1)


class TakesTest(unittest.TestCase):
    def test_a_bad_take_is_read_again_and_the_best_kept(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            ref = td / "ref.wav"
            write_wav(ref, 10)
            meta = {"id": "local_clone_t_1", "name": "T", "dir": str(td), "ref_sha": "x"}
            takes = iter([TEXT.replace("walked into the finest hotel in", ""), TEXT])
            calls = []

            def speak(text, r, lang, wav, seed, spell=""):
                calls.append(seed)
                write_wav(wav, 2.0)
                return text
            with mock.patch.object(lc, "get", lambda vid: meta), mock.patch.object(lc, "installed", lambda: True), \
                    mock.patch.object(lc, "_speak", speak), \
                    mock.patch.object(lc, "_hear", lambda engine, wav, code: heard(next(takes))), \
                    mock.patch("voices_openrouter._join", lambda parts, out: Path(out).write_bytes(b"x")):
                out, words = lc.tts(None, TEXT, "local_clone_t_1", td / "a.mp3", "en", log=lambda m: None)
            self.assertEqual(len(calls), 2)                              # the first take skipped words: again
            self.assertEqual(" ".join(w for w, _s, _e in words), TEXT)
            self.assertEqual(list(td.glob("a.mp3.clone_parts/*.take*.wav")), [])

    def test_a_take_that_passed_beats_a_failed_one_with_likelier_letters(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            write_wav(td / "ref.wav", 10)
            meta = {"id": "local_clone_t_1", "name": "T", "dir": str(td), "ref_sha": "x"}
            takes = iter([("first", 0.93, False), ("second", 0.91, True)])
            now = {}

            def speak(text, r, lang, wav, seed, spell=""):
                write_wav(wav, 2.0)
                return text

            def hear(engine, wav, code):
                now["t"] = next(takes)
                return [(now["t"][0], 0.0, 0.5)]
            with mock.patch.object(lc, "get", lambda vid: meta), mock.patch.object(lc, "installed", lambda: True), \
                    mock.patch.object(lc, "_speak", speak), mock.patch.object(lc, "_hear", hear), \
                    mock.patch.object(lc, "score", lambda e, t, h: (0.5, 0, now["t"][1])), \
                    mock.patch.object(lc, "ok", lambda e, t, h, said="": now["t"][2]), \
                    mock.patch("voices_openrouter._join", lambda parts, out: Path(out).write_bytes(b"x")):
                _out, words = lc.tts(None, TEXT, "local_clone_t_1", td / "a.mp3", "en", log=lambda m: None)
            self.assertEqual([w for w, _s, _e in words], ["second"])


class StuckWorkerTest(unittest.TestCase):
    def test_a_worker_that_does_not_answer_counts_as_stuck(self):
        fake = mock.Mock()
        fake.poll.return_value = None
        with mock.patch.object(lc, "_worker", lambda: fake), mock.patch.object(lc, "_reply", lambda t: None), \
                mock.patch.object(lc, "stop", lambda: None):
            with self.assertRaises(voices.VoiceStalled) as c:
                lc._speak("Hello.", "/tmp/ref.wav", "en", Path("/tmp/x.wav"), 1)
        self.assertEqual(voices._failure(c.exception), "stalled")
        with mock.patch.object(lv, "_worker", lambda: fake), mock.patch.object(lv, "_reply", lambda t: None), \
                mock.patch.object(lv, "stop", lambda: None):
            with self.assertRaises(voices.VoiceStalled):
                lv._speak("Hello.", "am_michael", "en-us", Path("/tmp/x.wav"), 1.0)


class AvailableTest(unittest.TestCase):
    def test_an_apple_silicon_mac_alone_is_no_voice_service(self):
        env = {"VOICE_PROVIDER": "algrow", "VOICE_FALLBACK": ""}
        with mock.patch.object(voices, "_env", lambda: env), mock.patch.object(lv, "installed", lambda: False), \
                mock.patch.object(lc, "supported", lambda: True), mock.patch.object(lc, "installed", lambda: True), \
                mock.patch.object(lc, "clones", lambda: [{"id": "local_clone_x"}]):
            self.assertFalse(voices.available()["local"])                # (a clone reads per channel: current())
            self.assertTrue(voices._clonable())                          # the Local tab still opens for the form

    def test_a_clone_counts_for_the_channel_that_picked_it(self):
        none = {k: False for k in voices.ORDER}
        picked = {"a": {"provider": "local", "voice_id": "local_clone_x", "voice_name": "Robin"}}
        with mock.patch.object(voices, "available", lambda: dict(none)), mock.patch.object(voices, "picks", lambda: picked), \
                mock.patch.object(voices, "describe", lambda *a, **k: {"id": a[1]}), \
                mock.patch.object(lc, "supported", lambda: True), mock.patch.object(lc, "installed", lambda: True), \
                mock.patch.object(lc, "clones", lambda: [{"id": "local_clone_x"}]):
            local = lambda st: next(p for p in voices.current(st, {})["providers"] if p["key"] == "local")
            self.assertTrue(local("a")["ok"])
            self.assertFalse(local("b")["ok"])                           # another channel: not set up by it
            self.assertTrue(local("b")["clones_ready"])                  # … but the clone can be picked there

if __name__ == "__main__":
    unittest.main()
