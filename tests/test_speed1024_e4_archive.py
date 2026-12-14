#!/usr/bin/env python3
"""tests/test_speed1024_e4_archive.py — speed 10-24, e4: the Internet Archive in the footage step, offline.

    /usr/bin/python3 -m unittest tests.test_speed1024_e4_archive -v

Measured 10-24 (a fresh 20-min Victor Lustig film): footage.archive_first 518 s for three films that do not show the
story ('Home Movies: Can 11303: Dearborn, Michigan', 'Holt of the Secret Service Part 1 (1941)', 'Fine Young
Cannibals - Suspicious Minds'), the picks held ~4 min after the YouTube watch by `ia_t.join()`; then footage.archive
594 s (three more unrelated films) holding every cut after the first picks.

  E4-1  FRONTIER_FAST_ARCHIVE_RELEVANCE (on): every Archive candidate judged against the story BEFORE any download or
        watch — one batched Claude call per pass, the verdicts cached in the job; a dropped film lets its ask take the
        next candidate; an unanswered call keeps every film, as before
  E4-2  FRONTIER_ARCHIVE_JOIN_S (unset: wait, as before): a ceiling on the picks' wait for the first Archive pass; what
        lands later joins the stretches before the second pass, or at the judge / top-up — never thrown away
  E4-3  FRONTIER_FAST_ARCHIVE_BESIDE_CUTS (on): the second Archive pass's watch runs beside the wide pass and the cuts;
        the empty stretches its films may answer pick after it, with the films, judged and held to the registry

Review fixes (10-24, ReviewFix*): the gate reads every proper name of the story and the sentence that found each film,
never calls one of the story's names a generic word, keeps a film when unsure, has a prompt version and a redo in its
cache, and waits FRONTIER_ARCHIVE_RELEVANCE_S (60 s) at most; the download repick reads the second pass's films (waits
for them when YouTube refuses); a first-pass film still at work is never a bare catalogue entry (no title, no credit);
_archive_waiting ignores search filler and years; a straggler leaves the in-flight set when its pass returns.

Every network, model and yt-dlp call is a stand-in (tests.test_speed_footage.Base: the Archive's urlopen refuses).
"""

import json
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from tests.test_speed_footage import Base2, Resp  # noqa: E402

import archiveorg  # noqa: E402
import footjudge  # noqa: E402
import speedlog  # noqa: E402
import youtube as yt  # noqa: E402

ENV = ("FRONTIER_FAST_ARCHIVE_RELEVANCE", "FRONTIER_ARCHIVE_JOIN_S", "FRONTIER_FAST_ARCHIVE_BESIDE_CUTS",
       "FRONTIER_FAST_IA_LANES", "FRONTIER_FAST_IA_ASKS_PAR", "FRONTIER_FAST_CUT_EARLY", "FRONTIER_FAST_ARCHIVE_EARLY",
       "FRONTIER_FAST_ARCHIVE_BESIDE_WATCH", "FRONTIER_FAST_LATE_LOGS", "FRONTIER_WATCH_STRAGGLER_S",
       "FRONTIER_STRAGGLER_S", "FRONTIER_FAST_STRAGGLERS", "FRONTIER_FAST_REPICK_PAR", "FRONTIER_LLM_CACHE",
       "YT_REPICK_DL", "YT_PICK_WORKERS", "FRONTIER_FAST_LOOKS_AT_CUT", "FRONTIER_TOKEN_DIET",
       "FRONTIER_ARCHIVE_RELEVANCE_S")


class E4Base(Base2):
    def setUp(self):
        super().setUp()
        self._e4 = {k: os.environ.get(k) for k in ENV}
        for k in ENV:
            os.environ.pop(k, None)
        os.environ["FRONTIER_FAST_IA_LANES"] = "0"           # no watcher keys here: every film counts as watchable
        self.logs_ = []
        yt._IA_WATCHING.clear()

    def tearDown(self):
        yt._IA_WATCHING.clear()
        for k, v in self._e4.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    def engine(self, verdict=None, raise_=None):
        """An engine whose _json_items answers the relevance gate: `verdict(title) -> bool | None` (None: no item for
        that film); every prompt is kept in self.prompts."""
        self.prompts = []
        logs = self.logs_

        def json_items(prompt, max_tokens=0, **kw):
            self.prompts.append(prompt)
            if raise_ is not None:
                raise raise_
            if "You screen Internet Archive films" not in prompt:
                return []
            films = prompt.split("The candidate films", 1)[1].split("For every film decide", 1)[0]
            out = []
            for line in films.strip().splitlines()[1:]:
                n, _, rest = line.partition(". ")
                if not n.strip().isdigit():
                    continue
                v = verdict(rest) if verdict else True
                if v is not None:
                    out.append({"n": int(n), "keep": v, "why": "not this story" if not v else "the story's place"})
            return out
        return type("E", (), {"STYLE_INFO": {"s": {"look": {}}}, "WPM": 140,
                              "log": staticmethod(lambda m: logs.append(str(m))),
                              "_json_items": staticmethod(json_items)})

    def said(self, part):
        return [m for m in self.logs_ if part in m]


def _film(ident, title, year="1925", desc="", for_w=None):
    return {"id": f"ia:{ident}/{ident}.mp4", "identifier": ident, "title": title, "year": year, "licence": "pd",
            "page": f"https://archive.org/details/{ident}", "height": 480, "size_mb": 20.0, "description": desc,
            "credit": f"Internet Archive — {title}", **({"for_w": for_w} if for_w is not None else {})}


SUSPICIOUS = _film("fyc_suspicious", "Fine Young Cannibals - Suspicious Minds", "", "music video")
HOMEMOVIE = _film("HomeMoviesCan11303", "Home Movies: Can 11303: Dearborn, Michigan", "", "family home movie")
PARIS = _film("paris1925", "Paris 1925: street life and the Eiffel Tower", "1925", "newsreel of Paris in 1925")
CRILLON = _film("crillon1926", "Place de la Concorde and the Hotel de Crillon", "1926", "Paris travelogue")


def _related(line):
    return any(w in line for w in ("Paris", "Concorde", "Crillon"))


STORY = [{"w": 0, "t": 0.0, "dur": 6.0, "q": "Paris 1925 archive footage", "need": "Paris streets 1925",
          "subject": "Paris street scenes and Eiffel Tower, May 1925", "text": "Paris, France. May 1925.",
          "mode": "literal", "beat": True, "person": ""},
         {"w": 1, "t": 6.0, "dur": 8.0, "q": "Hotel de Crillon Paris archive footage", "need": "Hotel de Crillon",
          "subject": "Hôtel de Crillon suite, Paris 1925", "text": "Inside a suite at the Hôtel de Crillon,",
          "mode": "literal", "beat": True, "person": "Victor Lustig"}]


# ── E4-1: the relevance gate ─────────────────────────────────────────────────────────────────────────────────────
class RelevanceGateTest(E4Base):
    def test_unrelated_films_are_left_out_in_one_call_and_cached(self):
        E = self.engine(_related)
        kept = yt.ia_relevant(E, self.job, STORY, [SUSPICIOUS, PARIS, HOMEMOVIE, CRILLON], title="The Man")
        self.assertEqual(kept, {"paris1925", "crillon1926"})
        self.assertEqual(len(self.prompts), 1)                  # one call for every candidate
        p = self.prompts[0]
        for part in ("Fine Young Cannibals - Suspicious Minds", "music video", "Victor Lustig", "1925",
                     "Hôtel de Crillon suite", '"suspicious"', "generic word"):
            self.assertIn(part, p)
        self.assertEqual(len(self.said("left out before any download")), 1)       # one log line
        line = self.said("left out before any download")[0]
        self.assertIn("2 of 4", line)
        self.assertIn("Fine Young Cannibals", line)
        cache = json.loads((self.job / "youtube" / yt.IA_REL_FILE).read_text(encoding="utf-8"))
        self.assertEqual({k: v["keep"] for k, v in cache["films"].items()},
                         {"fyc_suspicious": False, "paris1925": True, "HomeMoviesCan11303": False, "crillon1926": True})
        ev = self.events("ia_relevance")
        self.assertEqual((ev[0]["films"], ev[0]["dropped"]), (4, 2))
        # the same films again (the second pass, a top-up): the job's verdicts, no call
        again = yt.ia_relevant(E, self.job, STORY, [PARIS, SUSPICIOUS], title="The Man")
        self.assertEqual(again, {"paris1925"})
        self.assertEqual(len(self.prompts), 1)
        self.assertIn("from the job's cache", self.said("left out before any download")[-1])
        # one new film: only that one is asked
        new = _film("dearborn2", "Dearborn Michigan parade", "1950")
        self.assertEqual(yt.ia_relevant(E, self.job, STORY, [new, PARIS], title="The Man"), {"paris1925"})
        self.assertEqual(len(self.prompts), 2)
        self.assertIn("Dearborn Michigan parade", self.prompts[1])
        self.assertNotIn("Paris 1925: street life", self.prompts[1])

    def test_switch_off_keeps_everything_without_a_call(self):
        os.environ["FRONTIER_FAST_ARCHIVE_RELEVANCE"] = "0"
        E = self.engine(_related)
        self.assertEqual(yt.ia_relevant(E, self.job, STORY, [SUSPICIOUS, PARIS]), {"fyc_suspicious", "paris1925"})
        self.assertEqual(self.prompts, [])
        self.assertFalse((self.job / "youtube" / yt.IA_REL_FILE).exists())

    def test_an_unanswered_call_keeps_every_film_and_asks_again_later(self):
        for err in (RuntimeError("stalled"), SystemExit("Could not parse JSON")):
            E = self.engine(raise_=err)
            self.assertEqual(yt.ia_relevant(E, self.job, STORY, [SUSPICIOUS, PARIS]), {"fyc_suspicious", "paris1925"})
            self.assertFalse((self.job / "youtube" / yt.IA_REL_FILE).exists())
        self.assertTrue(self.said("relevance check unanswered"))
        # no Claude at all: kept, said
        self.assertEqual(yt.ia_relevant(None, self.job, STORY, [PARIS]), {"paris1925"})

    def test_a_film_the_answer_skips_stays_and_a_word_verdict_counts(self):
        E = self.engine(lambda line: None if "Home Movies" in line else ("false" if "Suspicious" in line else "true"))
        kept = yt.ia_relevant(E, self.job, STORY, [SUSPICIOUS, HOMEMOVIE, PARIS])
        self.assertEqual(kept, {"HomeMoviesCan11303", "paris1925"})
        cache = json.loads((self.job / "youtube" / yt.IA_REL_FILE).read_text(encoding="utf-8"))
        self.assertNotIn("HomeMoviesCan11303", cache["films"])  # no verdict: asked again next time

    def test_the_cache_is_the_whole_story_whatever_the_caller_hands(self):
        ydir = self.job / "youtube"
        ydir.mkdir(parents=True, exist_ok=True)
        (ydir / "needs.json").write_text(json.dumps(STORY), encoding="utf-8")
        E = self.engine(_related)
        yt.ia_relevant(E, self.job, STORY, [SUSPICIOUS, PARIS])
        # a top-up hands only its short stretch, and the picks wrote a person into needs.json meanwhile
        later = [dict(x, person=x["person"] or "André Poisson") for x in STORY]
        (ydir / "needs.json").write_text(json.dumps(later), encoding="utf-8")
        self.assertEqual(yt.ia_relevant(E, self.job, STORY[1:], [SUSPICIOUS, PARIS]), {"paris1925"})
        self.assertEqual(len(self.prompts), 1)                  # the same story: the cached verdicts
        # another script in this job: asked again
        (ydir / "needs.json").write_text(json.dumps([dict(STORY[0], subject="Chernobyl control room, 1986")]),
                                         encoding="utf-8")
        yt.ia_relevant(E, self.job, STORY, [PARIS])
        self.assertEqual(len(self.prompts), 2)

    def test_the_brief_names_people_years_and_subjects(self):
        b = yt._story_brief(STORY, "The Man Who Sold the Eiffel Tower Twice")
        self.assertIn("Title: The Man Who Sold the Eiffel Tower Twice", b)
        self.assertIn("People named: Victor Lustig", b)
        self.assertIn("Years named: 1925-1925", b)
        self.assertIn("- Paris street scenes and Eiffel Tower, May 1925", b)
        many = [dict(STORY[0], w=k, subject=f"subject {k}") for k in range(200)]
        self.assertEqual(sum(1 for ln in yt._story_brief(many).splitlines() if ln.startswith("- ")), 40)
        self.assertNotIn("People named", yt._story_brief(STORY, "T", people=False))

    def test_the_search_carries_what_a_film_is(self):
        doc = {"identifier": "paris1925", "title": "Paris 1925", "year": "1925", "downloads": 10,
               "licenseurl": "http://creativecommons.org/publicdomain/mark/1.0/", "collection": ["prelinger", "x", "y", "z"],
               "description": ["<p>Paris&nbsp;streets</p>", "in 1925"], "subject": ["Paris", "France"]}
        with mock.patch.object(archiveorg, "_get", return_value={"response": {"docs": [doc]}}), \
                mock.patch.object(archiveorg, "_yt", return_value=None):
            got = archiveorg.search("Paris 1925 streets", n=2)
        self.assertEqual(got[0]["description"], "Paris streets ; in 1925")
        self.assertEqual(got[0]["subjects"], "Paris; France")
        self.assertEqual(got[0]["collections"], ["prelinger", "x", "y"])


class GatedPassesTest(E4Base):
    """The two Archive passes ask the gate before anything is downloaded: a dropped film is never watched, and its ask
    takes its next candidate."""

    def cands(self, table):
        return mock.patch.object(archiveorg, "candidates",
                                 side_effect=lambda q, n=4, min_height=480, must=None, **k: [dict(c) for c in
                                                                                             table.get(q, [])])

    def test_the_first_pass_never_watches_an_unrelated_film(self):
        needs = [{"w": 0, "q": "suspicious minds dealer", "need": "a suspicious dealer"},
                 {"w": 1, "q": "secret service agents", "need": "agents"}]
        table = {"suspicious minds dealer": [SUSPICIOUS, PARIS], "secret service agents": [HOMEMOVIE, CRILLON]}
        watched, flight = [], []

        def shots(vid, work, spans=None, cfg=None):
            watched.append(vid)
            flight.append(set(yt._IA_WATCHING.get(str(self.job)) or ()))
            return {"vid": vid, "video": "a film"}
        cfg = {"sources": ["archive"], "archive_watch": 2, "archive_min_height": 360, "watcher": None}
        E = self.engine(_related)
        with self.cands(table), mock.patch.object(yt, "_story_words", return_value=[]), \
                mock.patch.object(yt, "shots", side_effect=shots), \
                mock.patch.object(yt, "usable", side_effect=lambda lg, *a, **k: [{"start": 1.0, "end": 6.0,
                                                                                  "shows": "x", "kind": "archive"}]):
            got = yt._archive_films(E, needs, set(), self.job / "youtube", cfg, {}, self.job)
        self.assertEqual(sorted(watched), sorted([PARIS["id"], CRILLON["id"]]))
        self.assertEqual(sorted(c["id"] for c, _r in got), sorted([PARIS["id"], CRILLON["id"]]))
        self.assertEqual(sum("You screen Internet Archive films" in p for p in self.prompts), 1)
        self.assertEqual(flight[0], {PARIS["id"], CRILLON["id"]})        # in flight while watched (2nd pass skips)
        self.assertEqual(yt._IA_WATCHING[str(self.job)], set())           # ...and no longer once back
        # a film another pass is watching right now is never asked for here
        yt._IA_WATCHING[str(self.job)] = {PARIS["id"]}
        watched.clear()
        with self.cands(table), mock.patch.object(yt, "_story_words", return_value=[]), \
                mock.patch.object(yt, "shots", side_effect=shots), \
                mock.patch.object(yt, "usable", side_effect=lambda lg, *a, **k: [{"start": 1.0, "end": 6.0,
                                                                                  "shows": "x", "kind": "archive"}]):
            yt._archive_films(E, needs, set(), self.job / "youtube", cfg, {}, self.job)
        self.assertEqual(watched, [CRILLON["id"]])
        yt._IA_WATCHING.clear()
        # 0: the old rule — the first candidate of each ask is watched
        os.environ["FRONTIER_FAST_ARCHIVE_RELEVANCE"] = "0"
        watched.clear()
        with self.cands(table), mock.patch.object(yt, "_story_words", return_value=[]), \
                mock.patch.object(yt, "shots", side_effect=shots), \
                mock.patch.object(yt, "usable", side_effect=lambda lg, *a, **k: [{"start": 1.0, "end": 6.0,
                                                                                  "shows": "x", "kind": "archive"}]):
            yt._archive_films(E, needs, set(), self.job / "youtube", cfg, {}, self.job)
        self.assertIn(SUSPICIOUS["id"], watched)

    def test_the_second_pass_asks_the_gate_once_and_marks_who_asked(self):
        empty = [{"w": 3, "q": "suspicious minds", "need": "n"}, {"w": 5, "q": "concorde hotel", "need": "n"}]
        table = {"suspicious minds": [SUSPICIOUS, HOMEMOVIE], "concorde hotel": [CRILLON, PARIS]}
        cfg = {"sources": ["archive"], "archive_watch": 4, "archive_min_height": 360, "watcher": None}
        E = self.engine(_related)
        with self.cands(table):
            got = yt._archive_second_asks(E, empty, empty, set(), self.job / "youtube", cfg, self.job, False, "T")
        self.assertEqual([(c["id"], c["for_w"]) for c in got], [(CRILLON["id"], 5)])
        self.assertEqual(len(self.prompts), 1)
        self.assertTrue(any(r["step"] == "footage.archive_asks" for r in speedlog.read(self.job, speedlog.TIMINGS)))
        # sequential asks (FRONTIER_FAST_IA_ASKS_PAR=0) are all read before the one call, too
        os.environ["FRONTIER_FAST_IA_ASKS_PAR"] = "0"
        (self.job / "youtube" / yt.IA_REL_FILE).unlink()
        with self.cands(table):
            got = yt._archive_second_asks(E, empty, empty, {CRILLON["id"]}, self.job / "youtube", cfg, self.job,
                                          False, "T")
        self.assertEqual([(c["id"], c["for_w"]) for c in got], [(PARIS["id"], 5)])
        self.assertEqual(len(self.prompts), 2)

    def test_waiting_stretches(self):
        empty = [{"w": 3, "q": "hotel crillon paris", "need": "the suite"},
                 {"w": 4, "q": "place concorde paris", "need": "the square"},
                 {"w": 5, "q": "alcatraz prison", "need": "a cell"}]
        self.assertEqual(yt._archive_waiting([dict(CRILLON, for_w=3)], empty), {3, 4})
        self.assertEqual(yt._archive_waiting([], empty), set())

    def test_join_cap_parsing(self):
        self.assertIsNone(yt._archive_join_cap())
        for v, want in (("45", 45.0), ("0", 0.0), ("-1", None), ("x", None), ("", None)):
            os.environ["FRONTIER_ARCHIVE_JOIN_S"] = v
            self.assertEqual(yt._archive_join_cap(), want)


# ── fetch_clips with every outside call a stand-in (tests.test_speed1023_c3_footage's harness, with an engine) ──────
def _shot(s, e, shows="crowd in the square"):
    return {"start": float(s), "end": float(e), "shows": shows, "kind": "news", "text": "", "i": 0}


def _needs(n):
    return [{"w": k, "t": 30.0 * k, "dur": 30.0, "q": f"q{k}", "q2": "", "qs": [f"q{k}"], "need": f"n{k}",
             "text": f"t{k}", "subject": ""} for k in range(n)]


class FetchE4(E4Base):
    def fetch(self, needs, found, logs, picks, E, cut=None, extra=(), used=None, shots=None, judge=None, force=False):
        def cut_clip(vid, s, e, dest, work, **kw):
            got = cut(vid, s, e, dest) if cut else 4.0
            if got > 0:
                Path(dest).write_bytes(f"{vid}-{s}".encode())
            return got
        ps = [mock.patch.object(yt, "available", return_value=True),
              mock.patch.object(yt, "plan_needs", return_value=needs),
              mock.patch.object(yt, "story_open", return_value=None),
              mock.patch.object(yt, "search", side_effect=lambda q, n=12, official=(): [dict(r) for r in found[q]]),
              mock.patch.object(yt.requests, "head", return_value=Resp(200)),
              mock.patch.object(yt.requests, "get", side_effect=AssertionError("network")),
              mock.patch.object(yt, "shots", side_effect=shots or (lambda vid, work, spans=None, cfg=None: {"vid": vid})),
              mock.patch.object(yt, "usable", side_effect=lambda log, *a, **k: [dict(s_) for s_ in
                                                                              logs.get(log.get("vid"), [])]),
              mock.patch.object(yt, "_used", side_effect=used or (lambda: {})),
              mock.patch.object(yt, "_remember"),
              mock.patch.object(archiveorg, "candidates", return_value=[]),
              mock.patch.object(yt, "namesakes", return_value=set()),
              mock.patch.object(yt, "want_seconds", return_value=0.0),
              mock.patch.object(yt, "_pick", side_effect=lambda e, t, batch, videos, *a, **k: picks(batch, videos)),
              mock.patch.object(yt, "thumb_height_ok", return_value=(True, 1080, 720)),
              mock.patch.object(yt, "cut_clip", side_effect=cut_clip),
              mock.patch.object(yt, "_signature", return_value=None),
              mock.patch.object(yt, "look_at_cut"),
              mock.patch.object(yt, "diversify", side_effect=lambda e, rows, *a, **k: rows),
              mock.patch.object(yt, "topup", side_effect=lambda e, j, rows, *a, **k: rows),
              mock.patch.object(yt, "supply_note", return_value={}),
              mock.patch.object(yt, "refused_now", return_value=False),
              mock.patch.object(yt, "last_error", return_value=""),
              mock.patch.object(yt, "_soundbites_early"),
              mock.patch.object(footjudge, "judge_new",
                                side_effect=judge or (lambda e, j, rows, *a, **k: rows))] + list(extra)
        for p_ in ps:
            p_.start()
        try:
            rows = yt.fetch_clips(E, "A script.", self.job, "s", force, "T")
        finally:
            for p_ in reversed(ps):
                p_.stop()
        for p in (self.job / "youtube").glob("yt_*.mp4"):
            p.unlink()
        (self.job / "youtube" / "clips.json").unlink(missing_ok=True)
        return rows

    @staticmethod
    def moments(rows):
        return sorted((r["w"], r["video"], float(r["start"]), float(r["end"])) for r in rows)

    @staticmethod
    def by_map(mapping):
        """The editor: every stretch takes every usable shot of the video `mapping` names for it."""
        def picks(batch, videos):
            out = []
            for x in batch:
                for v in videos:
                    if v["id"] == mapping.get(x["w"]):
                        for s_ in v.get("usable") or []:
                            out.append((x, v["id"], s_["start"], s_["end"], "", f"t{x['w']}"))
            return out
        return picks


FILM1 = {"id": "ia:film1", "title": "Concorde newsreel", "_title": "Concorde at Filton — newsreel", "for_w": 1,
         "height": 480, "credit": "c", "licence": "pd", "page": "p"}
FOUND2 = {"q0": [{"id": "vidaaaaaaaa", "title": "a", "channel": "c", "duration": 120.0}],
          "q1": [{"id": "vidbbbbbbbb", "title": "b", "channel": "c", "duration": 120.0}]}
LOGS2 = {"vidaaaaaaaa": [_shot(10, 14)], "vidbbbbbbbb": []}          # w1's own video logs nothing usable


class JoinCapTest(FetchE4):
    """E4-2: the first Archive pass brings the only footage of w1; the picks may go on without it."""

    def arm(self, cap, release_at):
        if cap is None:
            os.environ.pop("FRONTIER_ARCHIVE_JOIN_S", None)
        else:
            os.environ["FRONTIER_ARCHIVE_JOIN_S"] = str(cap)
        go = threading.Event()
        self.ia_done_at = []

        def archive_films(engine, needs_, seen, ydir, cfg, used_, job, about_games=False):
            go.wait(0.6 if release_at == "pick" else 5.0)     # (unset + "pick": nothing sets it before the join)
            self.ia_done_at.append(release_at)
            return [(dict(FILM1), [_shot(60, 65, "concorde takes off")])]

        def picks_(batch, videos):
            if release_at == "pick" and not go.is_set():
                go.set()
                for t in threading.enumerate():               # the film lands before these picks are back
                    if t.name == "footage-archive-early":
                        t.join(2.0)
            return self.by_map({0: "vidaaaaaaaa", 1: "ia:film1"})(batch, videos)

        self.judged = []

        def judge(e, j, rows, *a, **k):
            self.judged.append([r["video"] for r in rows])
            if release_at == "judge":
                go.set()
            return rows
        E = self.engine()
        rows = self.fetch(_needs(2), FOUND2, LOGS2, picks_, E, judge=judge,
                          extra=[mock.patch.object(yt, "_archive_films", side_effect=archive_films)])
        return self.moments(rows)

    def test_unset_waits_as_before(self):
        rows = self.arm(None, "pick")
        self.assertIn((1, "ia:film1", 60.0, 65.0), rows)
        self.assertFalse(self.events("archive_join_cap"))
        self.assertTrue(any(r["step"] == "footage.archive_wait" for r in speedlog.read(self.job, speedlog.TIMINGS)))

    def test_a_late_film_joins_before_the_second_pass(self):
        base = self.arm(None, "pick")
        late = self.arm(0.05, "pick")
        self.assertEqual(late, base)                            # the wide pass read it: the same film
        self.assertEqual(self.events("archive_join_cap")[0]["cap_s"], 0.05)
        self.assertTrue(self.said("still at work 0 s after the YouTube watch"))

    def test_a_film_later_still_joins_at_the_top_up(self):
        rows = self.arm(0.05, "judge")                          # it lands only while the clips are judged
        self.assertIn((1, "ia:film1", 60.0, 65.0), rows)        # never thrown away
        self.assertEqual(len(self.judged), 2)                   # ...and judged like every clip (the late round)
        self.assertEqual(self.judged[1], ["ia:film1"])
        ev = self.events("archive_late")
        self.assertTrue(ev and ev[-1]["wait"] and ev[-1]["picks"] == 1)

    def test_a_late_film_is_held_to_the_registry_as_it_reads_then(self):
        # another video took the film's moment while it was being watched: the hand-over reads the registry again
        state = {"n": 0}

        def used():
            state["n"] += 1
            return {"ia:film1": [(60.0, 65.0, "another-job")]} if state["n"] > 2 else {}
        os.environ["FRONTIER_ARCHIVE_JOIN_S"] = "0.05"
        go = threading.Event()

        def archive_films(engine, needs_, seen, ydir, cfg, used_, job, about_games=False):
            go.wait(5.0)
            return [(dict(FILM1), [_shot(60, 65, "concorde takes off"), _shot(100, 105, "concorde lands")])]

        def judge(e, j, rows, *a, **k):
            go.set()
            return rows
        rows = self.fetch(_needs(2), FOUND2, LOGS2, self.by_map({0: "vidaaaaaaaa", 1: "ia:film1"}), self.engine(),
                          used=used, judge=judge,
                          extra=[mock.patch.object(yt, "_archive_films", side_effect=archive_films)])
        m = self.moments(rows)
        self.assertNotIn((1, "ia:film1", 60.0, 65.0), m)        # never a moment another video used
        self.assertIn((1, "ia:film1", 100.0, 105.0), m)


class BesideCutsTest(FetchE4):
    """E4-3: w1 found nothing; the second Archive pass finds a film for it. The film's watch waits (up to a timeout)
    for the first cut — it can only see one when the pass runs beside the cuts."""

    def arm(self, beside: bool, reg=None):
        os.environ["FRONTIER_FAST_ARCHIVE_BESIDE_CUTS"] = "1" if beside else "0"
        os.environ["FRONTIER_FAST_CUT_EARLY"] = "0"            # every cut after the wide pass: the hold shows
        film = _film("film2", "Hotel de Crillon Paris 1925", "1925", "the hotel in 1925")
        cut_started = threading.Event()
        self.saw_cut = []
        logs = dict(LOGS2, **{film["id"]: [_shot(1, 6, "the hotel facade"), _shot(60, 65, "the hotel lobby")]})

        def shots(vid, work, spans=None, cfg=None):
            if vid == film["id"]:
                self.saw_cut.append(cut_started.wait(2.0 if beside else 0.2))
            return {"vid": vid, "video": "a 1925 film of a Paris hotel"}

        def cut(vid, s, e, dest):
            cut_started.set()
            return 4.0
        self.judged = []

        def judge(e, j, rows, *a, **k):
            self.judged += [r["video"] for r in rows]
            return rows
        E = self.engine(lambda line: "Crillon" in line)
        rows = self.fetch(_needs(2), FOUND2, logs, self.by_map({0: "vidaaaaaaaa", 1: film["id"]}), E, cut=cut,
                          shots=shots, judge=judge, used=reg,
                          extra=[mock.patch.object(yt, "_archive_films", return_value=[]),
                                 mock.patch.object(archiveorg, "candidates",
                                                   side_effect=lambda q, **k: [dict(SUSPICIOUS), dict(film)])])
        self.film = film
        return self.moments(rows)

    def test_the_second_pass_never_holds_the_cuts(self):
        on = self.arm(beside=True)
        self.assertEqual(self.saw_cut, [True])                  # a cut ran while the film was being watched
        off = self.arm(beside=False)
        self.assertEqual(self.saw_cut, [False])                 # 0: the cuts waited for the watch, as before
        self.assertEqual(on, off)                               # the same shots either way
        self.assertIn((1, self.film["id"], 1.0, 6.0), on)
        self.assertIn(self.film["id"], self.judged)             # the footage judge saw the Archive shots
        self.assertTrue(self.said("left out before any download"))     # the song never reached the watcher
        self.assertTrue(self.events("archive_beside_cuts"))

    def test_the_registry_holds_every_archive_shot(self):
        reg = lambda: {self.film["id"]: [(1.0, 6.0, "another-job")]} if hasattr(self, "film") else {}
        self.film = _film("film2", "x")
        on = self.arm(beside=True, reg=reg)
        self.assertNotIn((1, self.film["id"], 1.0, 6.0), on)
        self.assertIn((1, self.film["id"], 60.0, 65.0), on)


# ── review fixes (10-24) ─────────────────────────────────────────────────────────────────────────────────────────
def _long_story():
    """189 sentence beats like the measured Lustig film: the names that matter sit in beats a 40-subject sample skips."""
    beats = []
    for k in range(189):
        subj, text = f"Paris street {k}, 1925", f"Sentence {k} about the scheme."
        if k == 7:
            subj, text = "Lustig's childhood street, 1890s", "He grew up in Vienna, the son of a mayor."
        if k == 101:
            subj, text = "federal penitentiary, 1935", "In 1935 he was sent to Alcatraz."
        if k == 103:
            subj, text = "Treasury agents, 1935", "The U.S. Secret Service had followed him to New York."
        if k == 150:
            subj, text = "Eiffel Tower ironwork, 1925", "the Eiffel Tower stood above them."
        beats.append({"w": k, "t": float(k), "dur": 6.0, "q": f"q{k} archive footage", "need": f"n{k}",
                      "subject": subj, "text": text, "mode": "literal", "beat": True,
                      "person": "Victor Lustig" if k % 5 == 0 else ""})
    return beats


class ReviewFixGateTest(E4Base):
    def test_the_gate_reads_every_name_and_the_sentence_that_found_the_film(self):
        story = _long_story()
        brief = yt._story_brief(story, "The Man Who Sold the Eiffel Tower Twice")
        sample = brief.split("What the sentences show", 1)[1]
        self.assertNotIn("Alcatraz", sample)                    # (the 40-subject sample skips them...)
        names = brief.split("Names and places the narration uses: ", 1)[1].splitlines()[0]
        for w in ("Vienna", "Alcatraz", "Secret Service", "New York", "Eiffel Tower", "Victor Lustig"):
            self.assertIn(w, names)                             # (...the names line never does)
        for w in ("Sentence", "He", "In", "The", "Lustig's"):
            self.assertNotIn(f"; {w};", f"; {names};")          # a sentence's first word is not a name
        E = self.engine(lambda line: "Alcatraz" in line)
        alc = _film("alcatraz1934", "Alcatraz Island (1934)", "1934", "the federal penitentiary")
        kept = yt.ia_relevant(E, self.job, story, [dict(alc, _ia_for=yt._ia_for(
            {"w": 101, "must": ["alcatraz"], "years": [(1935, 1935)]}, yt._beat_index(story)))])
        self.assertEqual(kept, {"alcatraz1934"})
        p = self.prompts[0]
        self.assertIn("found for: federal penitentiary, 1935 (1935), names: alcatraz", p)
        self.assertIn("keep when unsure", p)
        self.assertNotIn("false when its title and description do not say", p)
        generic = p.split("a generic word", 1)[1].split(")", 1)[0]
        self.assertIn('"suspicious"', generic)
        for w in ("secret", "service", "tower"):               # the story's own names are never "generic"
            self.assertNotIn(f'"{w}"', generic)
        # a story without them keeps the examples
        self.assertIn('"tower"', yt._ia_generic(["Victor Lustig", "Paris"]))

    def test_the_first_pass_tells_the_gate_which_sentence_found_each_film(self):
        story = [dict(STORY[0]), dict(STORY[1])]
        cfg = {"sources": ["archive"], "archive_watch": 2, "archive_min_height": 360, "watcher": None,
               "archive_broad": False}
        E = self.engine(_related)
        with mock.patch.object(archiveorg, "candidates", side_effect=lambda q, **k: [dict(PARIS)]), \
                mock.patch.object(yt, "shots", side_effect=lambda vid, work, spans=None, cfg=None: {"vid": vid}), \
                mock.patch.object(yt, "usable", return_value=[]):
            yt._archive_films(E, story, set(), self.job / "youtube", cfg, {}, self.job)
        p = [q for q in self.prompts if "You screen Internet Archive films" in q][0]
        line = [ln for ln in p.splitlines() if ln.startswith("1. ")][0]
        self.assertIn("Paris 1925: street life and the Eiffel Tower", line)
        self.assertIn("found for: Paris street scenes and Eiffel Tower, May 1925 (1925), names: paris, eiffel", line)

    def test_a_new_prompt_version_or_a_redo_asks_again(self):
        E = self.engine(_related)
        yt.ia_relevant(E, self.job, STORY, [SUSPICIOUS, PARIS])
        yt.ia_relevant(E, self.job, STORY, [SUSPICIOUS, PARIS])
        self.assertEqual(len(self.prompts), 1)
        with mock.patch.object(yt, "IA_REL_VERSION", "3"):
            yt.ia_relevant(E, self.job, STORY, [SUSPICIOUS, PARIS])
        self.assertEqual(len(self.prompts), 2)                  # an older prompt's verdicts are not read

    def test_a_slow_answer_keeps_every_film_and_is_kept_for_the_next_pass(self):
        os.environ["FRONTIER_ARCHIVE_RELEVANCE_S"] = "0.2"
        self.assertEqual(yt._ia_rel_cap(), 0.2)
        inner = self.engine(_related)._json_items
        release = threading.Event()

        def slow(prompt, max_tokens=0, **kw):
            release.wait(5.0)
            return inner(prompt, max_tokens=max_tokens)
        E = type("E", (), {"log": staticmethod(lambda m: self.logs_.append(str(m))), "_json_items": staticmethod(slow)})
        import time as _t
        t0 = _t.time()
        kept = yt.ia_relevant(E, self.job, STORY, [SUSPICIOUS, PARIS])
        self.assertLess(_t.time() - t0, 2.0)                    # never the whole stall
        self.assertEqual(kept, {"fyc_suspicious", "paris1925"}) # every film kept, as for an unanswered call
        self.assertTrue(self.said("no answer in 0 s"))
        self.assertTrue(self.events("ia_relevance")[-1]["timed_out"])
        release.set()
        for t in threading.enumerate():
            if t.name == "footage-archive-relevance":
                t.join(5.0)
        cache = json.loads((self.job / "youtube" / yt.IA_REL_FILE).read_text(encoding="utf-8"))
        self.assertFalse(cache["films"]["fyc_suspicious"]["keep"])      # the late answer, written for the next pass
        E2 = self.engine(_related)
        self.assertEqual(yt.ia_relevant(E2, self.job, STORY, [SUSPICIOUS, PARIS]), {"paris1925"})
        self.assertEqual(self.prompts, [])                      # (the cached verdicts: no call)
        for v, want in (("", 60.0), ("0", None), ("-1", None), ("x", 60.0), ("30", 30.0)):
            os.environ["FRONTIER_ARCHIVE_RELEVANCE_S"] = v
            self.assertEqual(yt._ia_rel_cap(), want)

    def test_waiting_stretches_ignore_search_filler_and_years(self):
        empty = [{"w": 3, "q": "Vienna 1925 archive footage", "need": "period footage of Vienna"},
                 {"w": 4, "q": "Vienna street life 1925", "need": "Vienna street scene"}]
        film = _film("arch", "Archival footage: period street 1925", "1925", "archive footage of the 1920s")
        self.assertEqual(yt._archive_waiting([film], empty), set())     # filler and years only: nobody waits
        real = _film("vie", "Vienna street life", "1926", "trams in Vienna")
        self.assertEqual(yt._archive_waiting([real], empty), {4})

    def test_a_straggler_leaves_the_in_flight_set_when_its_pass_returns(self):
        os.environ["FRONTIER_STRAGGLER_S"] = "0"
        hold = threading.Event()

        def shots(vid, work, spans=None, cfg=None):
            if vid == CRILLON["id"]:
                hold.wait(5.0)                                  # the straggler
            return {"vid": vid}
        needs = [{"w": 0, "q": "paris", "need": "a"}, {"w": 1, "q": "crillon", "need": "b"}]
        cfg = {"sources": ["archive"], "archive_watch": 2, "archive_min_height": 360, "watcher": None}
        table = {"paris": [PARIS], "crillon": [CRILLON]}
        try:
            with mock.patch.object(archiveorg, "candidates", side_effect=lambda q, **k: [dict(c) for c in table[q]]), \
                    mock.patch.object(yt, "_story_words", return_value=[]), \
                    mock.patch.object(yt, "shots", side_effect=shots), \
                    mock.patch.object(yt, "usable", side_effect=lambda lg, *a, **k: [_shot(1, 6)]):
                got = yt._archive_films(self.engine(_related), needs, set(), self.job / "youtube", cfg, {}, self.job)
            self.assertEqual([c["id"] for c, _r in got], [PARIS["id"]])
            self.assertEqual(yt._IA_WATCHING.get(str(self.job)), set())    # the straggler too (it stayed for the job)
        finally:
            hold.set()


FOUND3 = dict(FOUND2, q2=[{"id": "vidcccccccc", "title": "c", "channel": "c", "duration": 120.0}])
LOGS3 = dict(LOGS2, vidcccccccc=[_shot(20, 24, "a street")])


class ReviewFixRepickTest(FetchE4):
    """A stretch whose YouTube download fails is picked again from what can be cut — the second Archive pass's films
    included, beside the cuts or not."""

    def arm(self, beside, refused):
        os.environ["FRONTIER_FAST_ARCHIVE_BESIDE_CUTS"] = "1" if beside else "0"
        os.environ["FRONTIER_FAST_CUT_EARLY"] = "0"
        film = _film("film2", "Hotel de Crillon Paris 1925", "1925", "the hotel in 1925")
        late = threading.Event()
        logs = dict(LOGS3, **{film["id"]: [_shot(1, 6, "the hotel facade"), _shot(60, 65, "the hotel lobby"),
                                           _shot(100, 105, "the hotel bar")]})

        def shots(vid, work, spans=None, cfg=None):
            if vid == film["id"]:
                late.wait(5.0 if beside else 0.3)              # a slow Archive download
            return {"vid": vid, "video": "a 1925 film of a Paris hotel"}

        def cut(vid, s, e, dest):                              # refused: every YouTube download fails; else only w0's
            return 4.0 if vid.startswith("ia:") or (not refused and vid == "vidcccccccc") else 0.0

        def picks(batch, videos):
            out = []
            for x in batch:
                for v in videos:
                    if v["id"] == {0: "vidaaaaaaaa", 1: film["id"], 2: "vidcccccccc"}.get(x["w"]) or (
                            x["w"] == 0 and v["id"].startswith("ia:")):
                        s_ = (v.get("usable") or [None])[-1 if x["w"] == 0 else 0]
                        if s_:
                            out.append((x, v["id"], s_["start"], s_["end"], "", f"t{x['w']}"))
                        break
            return out

        def judge(e, j, rows, *a, **k):
            late.set()
            return rows
        E = self.engine(lambda line: "Crillon" in line)
        rows = self.fetch(_needs(3), FOUND3, logs, picks, E, cut=cut, shots=shots, judge=judge,
                          extra=[mock.patch.object(yt, "_archive_films", return_value=[]),
                                 mock.patch.object(archiveorg, "candidates",
                                                   side_effect=lambda q, **k: [dict(SUSPICIOUS), dict(film)])])
        late.set()
        return sorted((r["w"], r["video"]) for r in rows)

    def test_refused_youtube_waits_for_the_films_at_the_repick(self):
        off = self.arm(False, refused=True)
        on = self.arm(True, refused=True)
        self.assertIn((0, "ia:film2/film2.mp4"), off)
        self.assertEqual(on, off)                               # review repro: stretch 0 ended with no clip
        self.assertTrue(any(r["step"] == "footage.archive_late_wait" for r in speedlog.read(self.job, speedlog.TIMINGS)))

    def test_a_lost_download_gets_the_films_when_they_come_in(self):
        off = self.arm(False, refused=False)
        on = self.arm(True, refused=False)
        self.assertIn((0, "ia:film2/film2.mp4"), off)
        self.assertEqual(on, off)
        ev = self.events("archive_late")
        self.assertTrue(ev and ev[-1]["wait"])                  # (the second pass was still out at the repick)


class ReviewFixCatalogueTest(FetchE4):
    def test_a_first_pass_film_still_at_work_is_never_a_bare_catalogue_entry(self):
        os.environ["FRONTIER_ARCHIVE_JOIN_S"] = "0.05"
        go = threading.Event()

        def archive_films(engine, needs_, seen, ydir_, cfg, used_, job, about_games=False):
            # the film is watched (its shot log lands in the catalogue) while _gather still waits for a straggler
            (ydir_ / "catalog").mkdir(parents=True, exist_ok=True)
            (ydir_ / "catalog" / f"{yt._safe(FILM1['id'])}.json").write_text(
                json.dumps({"id": FILM1["id"], "vid": FILM1["id"], "video": "Concorde at Filton", "shots": [1]}),
                encoding="utf-8")
            with yt._LOCK:
                yt._IA_WATCHING.setdefault(str(job), set()).add(FILM1["id"])
            go.wait(5.0)
            with yt._LOCK:
                yt._IA_WATCHING.get(str(job), set()).discard(FILM1["id"])
            return [(dict(FILM1), [_shot(60, 65, "concorde takes off")])]

        def judge(e, j, rows, *a, **k):
            go.set()
            return rows
        logs = dict(LOGS2, **{FILM1["id"]: [_shot(60, 65, "concorde takes off")]})
        rows = self.fetch(_needs(2), FOUND2, logs, self.by_map({0: "vidaaaaaaaa", 1: "ia:film1"}), self.engine(),
                          judge=judge, extra=[mock.patch.object(yt, "_archive_films", side_effect=archive_films)])
        mine = [r for r in rows if r["video"] == "ia:film1"]
        self.assertEqual([r["w"] for r in mine], [1])
        cred = self.job / "footage_credits.json"
        self.assertTrue(cred.exists())                          # review repro: the credit line was missing
        self.assertEqual(json.loads(cred.read_text(encoding="utf-8"))[0]["credit"], "c")

    def test_a_bare_entry_is_filled_in_place(self):
        bare = {"id": "ia:film1", "title": "", "channel": "Internet Archive", "usable": [_shot(1, 5)]}
        info, pool = {"ia:film1": bare}, [bare]
        yt._archive_assign(self.engine(), [], info, [(dict(FILM1), [_shot(60, 65)])])
        self.assertIs(info["ia:film1"], pool[0])                # the pool holding it reads the film now
        self.assertEqual((pool[0]["title"], pool[0]["credit"]), ("Concorde at Filton — newsreel", "c"))

    def test_a_redo_drops_the_relevance_verdicts(self):
        ydir = self.job / "youtube"
        for force in (False, True):
            ydir.mkdir(parents=True, exist_ok=True)
            (ydir / yt.IA_REL_FILE).write_text(json.dumps({"story": "x", "films": {}}), encoding="utf-8")
            self.fetch(_needs(2), FOUND2, LOGS2, self.by_map({0: "vidaaaaaaaa"}), self.engine(), force=force,
                       extra=[mock.patch.object(yt, "_archive_films", return_value=[])])
            self.assertEqual((ydir / yt.IA_REL_FILE).exists(), not force)


class WiringTest(unittest.TestCase):
    def test_wiring(self):
        import inspect
        src = inspect.getsource(yt.fetch_clips)
        self.assertIn("ia_t.join(cap_)", src)
        self.assertIn('_fast("ARCHIVE_BESIDE_CUTS")', src)
        self.assertIn("archive_late(wait=False)", src)
        self.assertIn("archive_late(wait=True)", src)
        self.assertLess(src.index("archive_late(wait=True)"), src.index('with _Step("footage.topup", job)'))
        self.assertLess(src.index("archive_late(wait=False)"), src.index('with _Step("footage.judge", job)'))
        fsrc = inspect.getsource(yt._archive_films)
        self.assertLess(fsrc.index("ia_relevant("), fsrc.index("ia_watchable("))       # before any watch
        self.assertLess(inspect.getsource(yt._archive_second_asks).index("ia_relevant("),
                        inspect.getsource(yt._archive_second_asks).index("ia_watchable("))
        self.assertIn('_named(engine, "namesakes.archive")', inspect.getsource(yt.ia_relevant))
        # review fix: the download repick hands the late Archive films in before its own Archive search and pool
        self.assertLess(src.index("archive_in(wait=refused)"), src.index("_archive_into(engine, lost_dl"))
        self.assertLess(src.index("in_flight_ = set(_IA_WATCHING"), src.index('(ydir / "catalog").glob("*.json")'))

    def test_the_call_runs_as_a_safety_check_without_thinking(self):
        try:
            import make_video as mv
        except Exception as e:                                 # noqa: BLE001
            self.skipTest(f"make_video not importable here: {e}")
        pol = mv.call_policy("namesakes.archive")              # the namesakes family: Sonnet, thinking off
        self.assertEqual((pol["model"], pol["thinking"]), (None, "off"))


if __name__ == "__main__":
    unittest.main()
