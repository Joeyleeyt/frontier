"""The free local voice (Robin 10-24: "něco, aby si nemuseli kupovat Algrow předplatný … lokální modely … dej tam
možnost, že můžou použít lokální") and OpenRouter's v4 / v4 Turbo choice.

    /usr/bin/python3 -m unittest tests.test_local_voice -v
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import local_voice as lv  # noqa: E402
import voices  # noqa: E402
import voices_openrouter as vo  # noqa: E402


class Engine:
    """A stand-in engine: what voices.py and local_voice.py read from make_video."""
    def __init__(self, provider="local", lang="en", picked=True):
        self.STYLE_INFO = {"doc": {"voice": {"gender": "male"}}}
        self.STYLE_VOICE = {"doc": "JBFqnCBsd6RMkjVDRZzb"}
        self.STYLE_VOICE_PROVIDER = {"doc": provider} if picked else {}
        self._RUN_LANG = {"code": lang}
        self.log = lambda *a, **k: None

    def _voice_provider(self, style=""):
        return self.STYLE_VOICE_PROVIDER.get(style, "")

    def _local_voice_ready(self, style=""):
        return lv.lang_ok(self._RUN_LANG["code"]) and (self.STYLE_VOICE_PROVIDER.get(style) == "local" or not style)

    def _openrouter_ok(self):
        return False

    def _custom_tts_ready(self):
        return False

    def _has_key(self, name):
        return False


class VoicesTest(unittest.TestCase):
    def test_voice_ids_and_languages(self):
        self.assertEqual(lv.kokoro_name("local_am_michael"), "am_michael")
        self.assertEqual(lv.kokoro_name("am_michael"), "am_michael")
        self.assertEqual(lv.kokoro_name("kokoro_am_michael"), "")      # ai33's Kokoro ids are not ours
        self.assertEqual(lv.kokoro_name("JBFqnCBsd6RMkjVDRZzb"), "")
        self.assertTrue(lv.lang_ok("en") and lv.lang_ok("es") and lv.lang_ok("pt-br"))
        self.assertFalse(lv.lang_ok("cs") or lv.lang_ok("de") or lv.lang_ok("pl"))
        self.assertFalse(lv.lang_ok("ja") or lv.lang_ok("zh"))          # espeak cannot phonemize them for Kokoro
        self.assertFalse(any(v[:1] in ("j", "z") for v in lv.VOICES))
        self.assertEqual(voices._eleven_id("local_am_michael"), "")      # never mistaken for an ElevenLabs id

    def test_the_channel_voice_by_language_and_gender(self):
        e = Engine()
        self.assertEqual(lv.engine_voice(e, "doc"), "local_am_michael")
        e.STYLE_INFO["doc"]["voice"]["gender"] = "female"
        self.assertEqual(lv.engine_voice(e, "doc"), "local_af_heart")
        e.STYLE_INFO["doc"]["voice"]["local_voice"] = "local_bm_george"
        self.assertEqual(lv.engine_voice(e, "doc"), "local_bm_george")
        e._RUN_LANG["code"] = "es"                                       # a British voice for a Spanish video: no
        self.assertEqual(lv.engine_voice(e, "doc"), "local_ef_dora")
        self.assertEqual(lv.engine_voice(e, "doc", "local_em_alex"), "local_em_alex")

    def test_better_grades_first_and_samples_once_installed(self):
        males = [r["id"] for r in lv.library(gender="male", language="en")["voices"]]
        self.assertLess(males.index("local_am_michael"), males.index("local_bm_george"))   # C+ before C
        with mock.patch.object(lv, "installed", lambda: True):
            self.assertEqual(lv.row("local_bm_george")["preview"], "/api/voices/local-sample?id=local_bm_george")
        with mock.patch.object(lv, "installed", lambda: False):
            self.assertEqual(lv.row("local_bm_george")["preview"], "")
        with tempfile.TemporaryDirectory() as td, mock.patch.object(lv, "SAMPLES", Path(td)), \
                mock.patch.object(lv, "tts", lambda text, v, out, **k: Path(out).write_bytes(b"x" * 2048)) as t:
            self.assertEqual(lv.sample("local_ef_dora").name, "local_ef_dora.mp3")
            with self.assertRaises(lv.LocalVoiceError):
                lv.sample("../../etc")

    def test_models_per_service(self):
        with mock.patch.object(voices, "_env", lambda: {}):
            self.assertEqual(voices.models("openrouter")["env"], "OPENROUTER_TTS_MODEL")
            self.assertEqual([o["value"] for o in voices.models("openrouter")["options"]],
                             ["", "elevenlabs/eleven-v4-turbo"])
            self.assertEqual(voices.models("elevenlabs")["current"], "eleven_v4")
            self.assertEqual(voices.models("ai33")["options"], [])
        with mock.patch.object(voices, "_env", lambda: {"ALGROW_TTS_MODEL": "eleven_multilingual_v2"}):
            self.assertEqual(voices.models("algrow")["current"], "eleven_multilingual_v2")

    def test_library_rows(self):
        lib = lv.library()
        self.assertEqual(lib["total"], len(lv.VOICES))
        self.assertEqual(lib["voices"][0]["id"], "local_af_heart")       # the best graded first
        self.assertTrue(all(r["id"].startswith("local_") for r in lib["voices"]))
        self.assertEqual({r["gender"] for r in lv.library(gender="male")["voices"]}, {"male"})
        self.assertTrue(all(r["language"] == "es" for r in lv.library(language="es")["voices"]))


class RoutingTest(unittest.TestCase):
    def test_local_is_free_and_never_a_silent_backup(self):
        self.assertEqual(voices.per_min("local"), 0.0)
        e = Engine(provider="ai33")
        avail = lambda: {"ai33": True, "algrow": True, "local": True, "elevenlabs": False, "openrouter": False,
                         "wavespeed": False}
        with mock.patch.object(voices, "available", avail):
            order = voices.failover_order(e, "doc", "ai33")
        self.assertEqual(order, ["ai33", "algrow"])                      # installed, not chosen: never reads
        e._local_voice_ready = lambda style="": True                     # chosen (a named backup): the last one
        with mock.patch.object(voices, "available", avail):
            self.assertEqual(voices.failover_order(e, "doc", "ai33")[-1], "local")
        bare = type("Bare", (), {"log": None})()                         # an engine that does not know the local voice
        with mock.patch.object(voices, "available", avail):
            self.assertFalse(voices._have(bare)["local"])

    def test_the_local_voice_reads_its_own_voice(self):
        e = Engine()
        vid, note = voices.voice_for(e, "local", "JBFqnCBsd6RMkjVDRZzb", "doc")
        self.assertEqual(vid, "local_am_michael")
        self.assertIn("local voice", note)
        vid, note = voices.voice_for(e, "local", "local_am_michael", "doc")
        self.assertEqual((vid, note), ("local_am_michael", ""))

    def test_a_pick_keeps_the_channels_elevenlabs_voice_for_backups(self):
        v = voices.with_pick({"voice_id": "JBFqnCBsd6RMkjVDRZzb", "provider": "ai33"},
                             {"provider": "local", "voice_id": "local_bm_george", "voice_name": "George"})
        self.assertEqual((v["provider"], v["local_voice"], v["voice_id"]),
                         ("local", "local_bm_george", "JBFqnCBsd6RMkjVDRZzb"))

    def test_a_channel_that_picked_it_reads_with_it_first(self):
        e = Engine(provider="local")
        with mock.patch.object(voices, "available", lambda: {"ai33": True, "algrow": False, "local": False,
                                                              "elevenlabs": False, "openrouter": False,
                                                              "wavespeed": False}):
            self.assertEqual(voices.failover_order(e, "doc", "local")[0], "local")

    def test_read_goes_to_the_local_voice(self):
        e = Engine()
        with mock.patch.object(lv, "tts_block") as tb:
            voices._read(e, "local", "Hello.", Path("/tmp/a.mp3"), Path("/tmp/a.srt"), "local_am_michael", "doc")
        tb.assert_called_once()


class SpeakTest(unittest.TestCase):
    def test_pieces_are_cached_and_joined(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "audio.mp3"
            calls = []

            def speak(text, name, lang, wav, speed=1.0):
                calls.append((name, lang, len(text)))
                Path(wav).write_bytes(b"RIFF" + b"\0" * 4000)
                return 3.0
            text = "\n\n".join(f"Paragraph {i}. " + "A sentence that goes on for a while. " * 20 for i in range(4))
            with mock.patch.object(lv, "_speak", speak), mock.patch.object(vo, "_join", lambda parts, o: o.write_bytes(b"x")):
                lv.tts(text, "local_bm_george", out, log=lambda m: None)
                n = len(calls)
                self.assertGreater(n, 1)
                self.assertEqual(calls[0][:2], ("bm_george", "en-gb"))
                lv.tts(text, "local_bm_george", out, log=lambda m: None)   # the same text again: every piece cached
                self.assertEqual(len(calls), n)
                lv.tts(text, "local_am_michael", out, log=lambda m: None)  # another voice: read again
                self.assertEqual(len(calls), 2 * n)

    def test_audio_tags_and_pause_marks_are_not_read(self):
        self.assertEqual(lv._clean(None, "[whispers] Hello <#0.6#> there."), "Hello , there.")

    def test_not_installed_says_how_to_install(self):
        with mock.patch.object(lv, "installed", lambda: False):
            lv._WORKER["p"] = None
            with self.assertRaises(lv.LocalVoiceError) as c:
                lv._worker()
        self.assertIn("Install", str(c.exception))


class WorkerTest(unittest.TestCase):
    def test_a_silent_worker_times_out_instead_of_hanging(self):
        import queue
        lv._WORKER["q"] = queue.Queue()
        self.assertIsNone(lv._reply(0.05))
        lv._WORKER["q"].put('{"ok": true}\n')
        self.assertEqual(lv._reply(1.0), '{"ok": true}\n')

    def test_python_versions_kokoro_onnx_supports(self):
        import subprocess as sp
        ok = lambda v: type("R", (), {"returncode": 0, "stdout": v})()
        with mock.patch.object(lv.subprocess, "run", lambda *a, **k: ok("True\n")):
            self.assertTrue(lv._python_ok("/x/python"))
        with mock.patch.object(lv.subprocess, "run", lambda *a, **k: ok("False\n")):   # 3.9 or 3.14+
            self.assertFalse(lv._python_ok("/x/python"))


class InstalledTest(unittest.TestCase):
    def test_installed_needs_the_mark_the_python_and_both_files(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            with mock.patch.multiple(lv, HOME=home, VENV=home / "venv", MODELS=home / "models", MARK=home / "i.json"):
                self.assertFalse(lv.installed())
                (home / "models").mkdir()
                py = lv._venv_python()
                py.parent.mkdir(parents=True)
                py.write_text("")
                for f, (size, _sha) in lv.FILES.items():
                    with open(home / "models" / f, "wb") as fh:
                        fh.truncate(size)
                self.assertFalse(lv.installed())                          # no mark: not finished
                (home / "i.json").write_text(json.dumps({"package": lv.PACKAGE}))
                self.assertTrue(lv.installed())
                with open(home / "models" / "voices-v1.0.bin", "wb") as fh:
                    fh.truncate(10)                                       # a cut download
                self.assertFalse(lv.installed())


class OpenRouterModelTest(unittest.TestCase):
    def test_v4_or_turbo_with_its_price(self):
        with mock.patch.object(vo, "_env", lambda: {}):
            self.assertEqual(vo.model(), "elevenlabs/eleven-v4")
            self.assertEqual(vo.per_min(), 0.072)
        with mock.patch.object(vo, "_env", lambda: {"OPENROUTER_TTS_MODEL": "elevenlabs/eleven-v4-turbo"}):
            self.assertEqual(vo.model(), "elevenlabs/eleven-v4-turbo")
            self.assertEqual(vo.per_min(), 0.036)
            self.assertEqual(voices.per_min("openrouter"), 0.036)
        with mock.patch.object(vo, "_env", lambda: {"OPENROUTER_TTS_MODEL": "eleven-v4-turbo"}):
            self.assertEqual(vo.model(), "elevenlabs/eleven-v4-turbo")
        with mock.patch.object(vo, "_env", lambda: {"OPENROUTER_TTS_MODEL": "something/else"}):
            self.assertEqual(vo.model(), "elevenlabs/eleven-v4")             # never an unknown model

    def test_the_request_names_the_model_in_use(self):
        sent = {}

        class R:
            status_code, content = 200, b"ID3" + b"\0" * 600

        def post(url, json=None, headers=None, timeout=None):
            sent.update(json)
            return R()
        with mock.patch.object(vo, "_env", lambda: {"OPENROUTER_TTS_MODEL": "elevenlabs/eleven-v4-turbo"}), \
                mock.patch.object(vo, "_key", lambda: "k"), mock.patch("requests.post", post):
            vo._post("Hi there.", "callum")
        self.assertEqual(sent["model"], "elevenlabs/eleven-v4-turbo")


if __name__ == "__main__":
    unittest.main()
