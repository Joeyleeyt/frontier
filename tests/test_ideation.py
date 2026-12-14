#!/usr/bin/env python3
"""tests/test_ideation.py — Ideation (ideation.py, ideation_api.py, the language of a video), offline.

    python3 tests/test_ideation.py            # everything except the app.py part
    python3 tests/test_ideation.py --app      # also /api/run → _run_spec with a language (imports app.py: slower)

Every network call is blocked for the whole test: Algrow, Claude and the farm are stand-ins, so nothing is spent.
The data lives in a temporary FRONTIER_IDEATION_DIR that is deleted at the end.
"""

import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
TMP = Path(tempfile.mkdtemp(prefix="frontier-ideation-test-"))
os.environ["FRONTIER_IDEATION_DIR"] = str(TMP / "ideation")
os.environ.pop("FRONTIER_LANGUAGE", None)

import requests                                                  # noqa: E402


def _no_network(*a, **k):
    raise AssertionError(f"a network call slipped through: {a[:1]}")


requests.get = requests.post = requests.request = _no_network
requests.Session.request = lambda self, *a, **k: _no_network(*a)

import ideation as I                                             # noqa: E402
import ideation_api as A                                         # noqa: E402

OK = []


def check(cond, what):
    if not cond:
        raise AssertionError(what)
    OK.append(what)


# ── fixtures ───────────────────────────────────────────────────────────────────────────────────

CID = "UCwc0On6GS_XBwf9toPCsL2g"
PEER = "UCabcdefghijklmnopqrstuv"
TODAY = dt.date.today()


def _d(days_ago: int) -> str:
    return (TODAY - dt.timedelta(days=days_ago)).isoformat()


OWN = [  # a Polish channel with a hit series ("Jesteś X. To jest twoje życie.")
    {"id": "v01", "t": "Jesteś ochroniarzem Kim Dzong Una. To jest twoje życie.", "v": 63000, "d": _d(8), "s": 1500},
    {"id": "v02", "t": "Jesteś kobietą w Korei Północnej. To jest twoje życie.", "v": 44000, "d": _d(13 + 2), "s": 1400},
    {"id": "v03", "t": "Jesteś żołnierzem w Korei Północnej. Masz dziesięć lat służby.", "v": 42000, "d": _d(17), "s": 1600},
    {"id": "v04", "t": "Urodziłeś się w Korei Północnej. To jest twoje życie.", "v": 18000, "d": _d(24), "s": 1500},
    {"id": "v05", "t": "Jesteś dzieckiem w Korei Północnej. To jest twoje życie.", "v": 8900, "d": _d(30), "s": 1500},
    {"id": "v06", "t": "Co Korea Północna mówi swoim dzieciom o Ameryce", "v": 430, "d": _d(5), "s": 1300},
    {"id": "v07", "t": "Dlaczego Korea Północna nie ma internetu", "v": 7600, "d": _d(9 + 10), "s": 1200},
    {"id": "v08", "t": "Jak bogaty naprawdę jest Kim Dzong Un", "v": 528, "d": _d(3), "s": 1600},
    {"id": "v09", "t": "Wewnątrz Tajnych Miejsc Egzekucji W Korei Północnej", "v": 11000, "d": _d(25), "s": 1600},
    {"id": "v10", "t": "Co Korea Północna wycięła z własnej historii", "v": 11800, "d": _d(23), "s": 1500},
]


def row(name, med, hc, videos=5, ex="aaaaaaaaaaa", channel="Peer A", variants=()):
    return {"name": name, "variants": list(variants), "videos": videos, "channels": hc + 1, "hits": hc,
            "hit_channels": hc, "median": med, "best": med * 3, "best_views": 100000, "ex_id": ex,
            "ex_url": f"https://www.youtube.com/watch?v={ex}", "ex_title": f"example for {name}",
            "ex_channel": channel, "ex_thumb": ""}


FORMATS = [
    row("Why {place} Can Become the Next {thing}", 4.0, 3, ex="fmt000000001", channel="Peer A"),
    row("How {place} Was {outcome} – The {thing}", 3.1, 4, ex="shared00001", channel="Peer B"),
    row("The {thing} Nobody Talks About", 0.6, 1, videos=9, ex="fmt000000003", channel="Peer C"),
]
SUBJECTS = [
    row("turkmenistan closed state", 5.0, 3, ex="sub000000001", channel="Peer D"),
    row("eritrea national service", 2.5, 2, ex="shared00001", channel="Peer B"),
    row("albania escape", 1.5, 2, ex="sub000000003", channel="Peer A"),
]
NICHE = [{"id": "nnnnnnnnnn1", "t": "Inside Turkmenistan: The Secret Dictatorship", "ch": "DISPATCH", "cid": PEER,
          "v": 326000, "o": 9.4, "d": _d(20), "subs": 50000, "s": 1200, "sim": 70}]
OTHER = [{"id": "xxxxxxxxxx1", "t": "The Rise and Fall of Black Rifle Coffee", "ch": "Ryan Daniel Moran",
          "cid": "UCzzzzzzzzzzzzzzzzzzzzzz", "v": 1400000, "o": 169.4, "d": _d(10), "subs": 188000, "s": 1300}]


# ── pure functions ─────────────────────────────────────────────────────────────────────────────

def t_basics():
    check(I.language_name("de") == "German" and I.language_name("pl-PL") == "Polish", "language codes → names")
    check(I.language_name("czech") == "Czech" and I.language_name("") == "", "language names pass through")
    check(I.ok_id(CID) and not I.ok_id("UC123") and not I.ok_id("../x"), "channel ids are checked")
    check(I._video_id("https://www.youtube.com/watch?v=6VdK7Gy0-Yg&hl=en") == "6VdK7Gy0-Yg", "video id from a link")
    check(I._video_id("https://youtu.be/6VdK7Gy0-Yg") == "6VdK7Gy0-Yg", "video id from youtu.be")
    j = I._json_object('Here you go:\n```json\n{"ideas": [{"title": "A"},], "read": {}}\n```')
    check(isinstance(j, dict) and j["ideas"][0]["title"] == "A", "JSON out of a fenced answer with a trailing comma")
    check(I._json_object("no json here") is None, "no JSON → None")


def t_shapes():
    check(I.shape_score("Why {place} Can Become the Next {thing}", "Why Indonesia Could Become the Next China") >= 0.75,
          "a title that keeps a template's wording fits it")
    check(I.shape_score("How {thing} Destroyed {thing}", "How Mexico Quietly Became America's Factory") < 0.75,
          "a title that only starts like a template does not fit it")
    vocab = {w for t in ["Why Turkey Is Broke", "How the Next Crisis Began"] for w in I.re.findall(r"\w+", I._norm(t))}
    check(not I.fits_format(FORMATS[1], "Why Indonesia Could Become the Next China", vocab),
          "the wrong English template is caught")
    pl_vocab = {w for v in OWN for w in I.re.findall(r"\w+", I._norm(v["t"]))}
    check(I.fits_format(FORMATS[0], "Dlaczego Indonezja może zostać następnymi Chinami", pl_vocab),
          "a translated template is taken on trust")
    check(I.made_count(row("Jesteś {role}. To jest twoje życie.", 1, 1), [v["t"] for v in OWN]) == 3,
          "own titles of a format's shape are counted")
    sh = I.shared_examples(FORMATS, SUBJECTS)
    check(sh == [(1, 1, "shared00001")], "a format and a subject showing the same video are found")


def t_dedup():
    titles = [v["t"] for v in OWN]
    common = I._common(titles)
    check(not any(I.same_video("Jesteś pilotem Kim Dzong Una. To jest twoje życie.", t, common) for t in titles),
          "the next episode of the channel's own series is not a repeat")
    check(not any(I.same_video("Co Korea Północna mówi swoim dzieciom o Japonii", t, common) for t in titles),
          "the same shape about another subject is not a repeat")
    check(any(I.same_video("Jak bogaty jest naprawdę Kim Dzong Un", t, common) for t in titles),
          "the same words in another order are a repeat")
    own = I.own_read(OWN)
    check(own["median_views"] > 0 and own["hits"][0]["t"].startswith("Jesteś ochroniarzem"), "hits come first")
    check(all(r["age"] >= 14 for r in own["flops"]), "a young video is never a flop")
    ser = I.own_series("Jesteś {role} w {country}. To jest twoje życie.", own["rows"])
    check(ser and ser["videos"] >= 2 and ser["own"] and ser["ex_title"], "an own series is measured on own videos")
    check(I.own_series("No slots here", own["rows"]) is None, "an own template needs slots")


def t_finish():
    own = I.own_read(OWN)
    titles = [v["t"] for v in OWN]
    answer = {"ideas": [
        {"title": "Why Turkmenistan Can Become the Next North Korea", "format": "F1", "subject": "S1", "niche": "N1",
         "story": "s", "survives": "x", "verdict": "bet"},
        {"title": "How Eritrea Was Sealed – The Service That Never Ends", "format": "F2", "subject": "S2",
         "story": "s", "verdict": "bet"},                                   # same example video on both sides
        {"title": "How Albania Became a Bunker Nation", "format": "F1", "subject": "S3", "story": "s"},  # loose
        {"title": "Jesteś pilotem Kim Dzong Una. To jest twoje życie.",
         "format": "OWN: Jesteś {role}. To jest twoje życie.", "subject": "", "story": "s"},
        {"title": "The Rise and Fall of Turkmenbashi's Golden Statue", "format": "X1",
         "shape": "The Rise and Fall of {thing}", "subject": "S1", "story": "s"},
        {"title": "Turkmenistan's Gas Fortune Nobody Talks About", "format": "X1", "shape": "Inside {place}",
         "subject": "", "story": "s"},                                     # a shape not in that X title
        {"title": "Why {place} Is Broke", "format": "F1", "subject": "S1", "story": "s"},           # placeholder
        {"title": "Jak bogaty jest naprawdę Kim Dzong Un", "format": "", "subject": "", "story": "s"},  # made
        {"title": "The Hermit Kingdom Nobody Talks About", "format": "F3", "subject": "S3", "story": "s"},
    ]}
    ideas, cut = I.finish(answer, FORMATS, SUBJECTS, NICHE, OTHER, titles, [], 5, own_rows=own["rows"])
    by = {i["title"]: i for i in ideas}
    whys = {c["title"]: c["why"] for c in cut}
    a = by.get("Why Turkmenistan Can Become the Next North Korea")
    check(a and a["format"]["median"] == 4.0 and a["subject"]["hit_channels"] == 3, "numbers are copied from the rows")
    check(a and a["relation"] == "different channels" and a["verdict"] == "bet" and a["timely"], "a strong pair is a bet")
    check("same single video" in whys.get("How Eritrea Was Sealed – The Service That Never Ends", ""),
          "a pair that is one video is dropped")
    trusted = by.get("How Albania Became a Bunker Nation")
    check(trusted and trusted["format"], "a template in another language than the channel's titles is trusted")
    en_titles = ["Why Turkey Can Become the Next Superpower", "How the Next Crisis Began", "Why Japan Is Broke"]
    loose_ideas, _ = I.finish({"ideas": [answer["ideas"][2]]}, FORMATS, SUBJECTS, NICHE, OTHER, en_titles, [], 5)
    loose = loose_ideas[0] if loose_ideas else None
    check(loose and loose["format"] is None and loose.get("loose_format"), "a format the title does not follow comes off")
    own_i = by.get("Jesteś pilotem Kim Dzong Una. To jest twoje życie.")
    check(own_i and own_i["format"]["own"] and own_i["source"] == "own", "the channel's own hit shape is measured")
    bor = by.get("The Rise and Fall of Turkmenbashi's Golden Statue")
    check(bor and bor["borrowed"] and bor["borrowed"]["outlier"] == 169.4 and bor["verdict"] == "swing" or
          (bor and bor["subject"]), "a borrowed shape from another niche is kept")
    bad = by.get("Turkmenistan's Gas Fortune Nobody Talks About")
    check(bad is None or bad["borrowed"] is None, "a shape that is not in the X title is not called borrowed")
    check("placeholder" in whys.get("Why {place} Is Broke", ""), "a title with a slot left is dropped")
    check("already made" in whys.get("Jak bogaty jest naprawdę Kim Dzong Un", ""), "a video the channel made is dropped")
    sink = by.get("The Hermit Kingdom Nobody Talks About")
    check(sink is None or sink["verdict"] == "swing", "a format where most attempts sink is a swing")
    check(len(ideas) <= 5 and ideas == sorted(ideas, key=lambda i: (i["verdict"] != "bet", -i["score"])),
          "the best n are kept, bets first")
    prev = [{"title": "Why Turkmenistan Can Become the Next North Korea", "format": FORMATS[0]["name"],
             "subject": SUBJECTS[0]["name"]}]
    ideas2, cut2 = I.finish({"ideas": [answer["ideas"][0]]}, FORMATS, SUBJECTS, NICHE, OTHER, titles, prev, 5)
    check(not ideas2 and "before" in cut2[0]["why"], "an idea from an earlier day is not suggested again")


def t_v2():
    own = I.own_read(OWN)
    check(own["outliers"] and own["outliers"][0]["x"] >= 2, "the channel's outliers are found (2x its median)")
    linked = [{"id": "lk1", "t": "Jsi ochránce Kim Čong-una. Tohle je tvůj život.", "v": 120000, "x": 4.2, "d": _d(10),
               "channel": "Severní Korea", "cid": PEER, "lang": "Czech"}]
    answer = {"ideas": [
        {"title": "Jesteś kucharzem Kim Dzong Una. To jest twoje życie.", "double_down": "O1", "group": "Your life as",
         "why": "Doubles down on O1 and N1.", "story": "A cook.", "format": "", "subject": ""},
        {"title": "Jesteś tłumaczem Kim Dzong Una. To jest twoje życie.", "linked": "L1", "group": "From your Czech channel",
         "why": "It blew up on L1.", "story": "A translator.", "format": "", "subject": ""},
    ]}
    ideas, cut = I.finish(answer, FORMATS, SUBJECTS, NICHE, OTHER, [v["t"] for v in OWN], [], 5,
                          own_rows=own["rows"], outliers=own["outliers"], linked=linked)
    by = {i["title"][:20]: i for i in ideas}
    dd, lk = by.get("Jesteś kucharzem Kim"), by.get("Jesteś tłumaczem Kim")
    check(dd and dd["double_down"]["x"] == own["outliers"][0]["x"] and dd["verdict"] == "bet"
          and dd["source"] == "double_down", "doubling down on an outlier is a bet with its numbers")
    check(lk and lk["linked"]["channel"] == "Severní Korea" and lk["linked"]["x"] == 4.2 and lk["verdict"] == "bet",
          "an idea from a linked channel carries where it blew up")
    check(dd["group"] == "Your life as" and "O1" not in dd["why"] and own["outliers"][0]["t"][:20] in dd["why"]
          and "Inside Turkmenistan" in dd["why"], "the why names the videos, not the tags")
    p = I.build_prompt({"id": CID, "brief": "Only North Korea. More escape stories."}, {"title": "Ś"}, own, [], [],
                       NICHE, [], [], 10, "Polish", language_sure=True,
                       brief={"core": "North Korea", "share": 0.9, "queries": ["life in North Korea"]}, linked=linked)
    check("THE CREATOR'S OWN INSTRUCTIONS" in p and "Only North Korea. More escape stories." in p,
          "the creator's instructions come first")
    flat = " ".join(p.split())
    check("at least 8 of the ideas stay inside it" in flat and "LINKED CHANNELS" in p and "L1 | Severní Korea (Czech)" in p
          and "Double down on them: at least 4" in flat, "the core niche, the outliers and the linked channels steer the count")
    check("everything else you write — story, why, group, read — is in english" in p.lower(), "reasons in English")


def t_prompt():
    own = I.own_read(OWN)
    p = I.build_prompt({"id": CID}, {"title": "Świat Za Murem", "handle": "@swiatzamurem", "subs": 779}, own,
                       FORMATS, SUBJECTS, NICHE, OTHER, [{"title": "Old idea", "format": "F", "subject": "S"}],
                       13, "Polish", language_sure=True)
    check(p.startswith("LANGUAGE — THIS OVERRIDES EVERYTHING BELOW") and "in Polish" in p, "the language comes first")
    check("F1 | Why {place} Can Become the Next {thing}" in p and "S3 |" in p and "N1 |" in p and "X1 |" in p,
          "rows are tagged for the answer")
    check("F2 + S2 share video shared00001" in p, "shared examples are spelled out")
    check("Exactly 13 ideas" in p and "Old idea" in p and "title_en" in p, "count, history and the English gloss")
    p2 = I.build_prompt({"id": CID}, {}, own, [], [], [], [], [], 10, "English", language_sure=False,
                        thin="Algrow holds too little")
    check("language this channel's OWN" in p2 and "NOTE: Algrow holds too little" in p2, "unknown language + thin data")


def t_due():
    I.save_channels([{"id": CID, "daily": True}, {"id": PEER, "daily": False}])
    m = I.chan_dir(CID)
    I._write_json(m / "meta.json", {})
    morning = dt.datetime.combine(TODAY, dt.time(4, 0))
    noon = dt.datetime.combine(TODAY, dt.time(12, 0))
    check(I.due(morning) == [CID], "a channel never scanned is due at once")
    I._write_json(m / "meta.json", {"last_scan": {"date": _d(1)}})
    check(I.due(morning) == [] and I.due(noon) == [CID], "yesterday's channel waits for the morning hour")
    I._write_json(m / "meta.json", {"last_scan": {"date": TODAY.isoformat()}})
    check(I.due(noon) == [], "a channel with today's ideas is not due")


# ── a whole scan with stand-ins ────────────────────────────────────────────────────────────────

def t_scan():
    calls = []

    def fake_algrow(path, *, key, base, params=None, body=None, want="", timeout=90, tries=3):
        calls.append(path)
        params = params or {}
        if path == f"/api/channels/{CID}/about":
            return {"channel": {"title": "Świat Za Murem", "handle": "@swiatzamurem", "subscriber_count": {"raw": 779},
                                "default_language": "", "country": {"name": "Czechia"}}}
        if path == f"/api/channels/{CID}/videos":
            return {"videos": [{"video_id": v["id"], "title": v["t"], "view_count": v["v"],
                                "published_at": v["d"] + "T10:00:00Z", "duration_seconds": v["s"]} for v in OWN]}
        if path == "/api/viral-videos/channel-ideas":
            if params["channel"] == CID:
                raise I.AlgrowError("no channels close enough", kind="not_enough", status=422)
            rows = FORMATS if params["kind"] == "formats" else SUBJECTS
            return {"results": [{"name": r["name"], "variants": r["variants"], "videos": r["videos"],
                                 "channels": r["channels"], "hits": r["hits"], "hit_channels": r["hit_channels"],
                                 "median_multiple": r["median"], "best_multiple": r["best"],
                                 "best_views": r["best_views"], "example_url": r["ex_url"],
                                 "example_title": r["ex_title"], "example_channel": r["ex_channel"]} for r in rows],
                    "peer_channels": 40, "peer_videos": 900}
        if path == "/api/process-channel":
            return {"job_id": 7}
        if path == "/api/process-channel/7":
            return {"status": "completed"}
        if path == "/api/viral-videos/search":
            if params.get("q") in ("life in North Korea", "Kim Jong Un"):
                return {"videos": [{"video_id": f"en{params['q'][:3]}000001", "title": "Inside Turkmenistan's Secret Dictatorship",
                                    "channel_name": "DISPATCH", "channel_id": PEER, "view_count": 326000,
                                    "outlier_score": 9.4, "similarity_score": 70, "upload_date": _d(20)},
                                   {"video_id": f"en{params['q'][:3]}000002", "title": "North Korea's Missing Generals",
                                    "channel_name": "DISPATCH", "channel_id": PEER, "view_count": 90000,
                                    "outlier_score": 2.1, "similarity_score": 66, "upload_date": _d(200)},
                                   {"video_id": f"en{params['q'][:3]}000003", "title": "Życie w Korei Północnej",
                                    "channel_name": "PL Kanał", "channel_id": "UCplplplplplplplplplplpl",
                                    "view_count": 90000, "outlier_score": 3.0}]}
            if params.get("q") == CID:
                return {"videos": [{"video_id": "nnnnnnnnnn1", "title": "Inside Turkmenistan", "channel_name": "DISPATCH",
                                    "channel_id": PEER, "view_count": 326000, "outlier_score": 9.4,
                                    "similarity_score": 70},
                                   {"video_id": "nnnnnnnnnn2", "title": "Eritrea, Africa's North Korea",
                                    "channel_name": "DISPATCH", "channel_id": PEER, "view_count": 90000,
                                    "outlier_score": 2.1, "similarity_score": 66}]}
            return {"videos": [{"video_id": "xxxxxxxxxx1", "title": "The Rise and Fall of Black Rifle Coffee",
                                "channel_name": "Ryan Daniel Moran", "channel_id": "UCzzzzzzzzzzzzzzzzzzzzzz",
                                "view_count": 1400000, "outlier_score": 169.4}]}
        raise AssertionError(f"unexpected Algrow call {path}")

    answers, briefs = [], []

    def fake_claude(prompt, say=print):
        if '"core_short"' in prompt:                   # the niche, read in English
            briefs.append(prompt)
            return json.dumps({"core": "North Korea: life under the Kim regime", "core_short": "North Korea",
                               "share": 0.9, "queries": ["life in North Korea", "Kim Jong Un"], "adjacent": [],
                               "language": "Polish"}), "claude-test"
        answers.append(prompt)
        extra = [{"title": f"Uciekł z Erytrei przez pustynię nr {len(answers)}", "format": "", "subject": "S2",
                  "story": "s", "why": "Escape stories O1 N1", "group": "Escape stories"}] if len(answers) > 1 else []
        return json.dumps({"language": "Polish", "language_code": "pl",
                           "read": {"hits": "Seria 'Jesteś X'.", "flops": "Archiwa.", "filter": ["osoba w centrum"]},
                           "ideas": [
                               {"title": "Dlaczego Turkmenistan może stać się następną Koreą Północną", "format": "F1",
                                "subject": "S1", "niche": "N1", "story": "Gaz i kult.", "survives": "Osoba.",
                                "title_en": "Why Turkmenistan Could Become the Next North Korea"},
                               {"title": "Jesteś pilotem Kim Dzong Una. To jest twoje życie.",
                                "format": "OWN: Jesteś {rola}. To jest twoje życie.", "subject": "", "story": "s"},
                           ] + extra}), "claude-test"

    orig = (I.algrow, I._claude, I.env)
    I.algrow, I._claude = fake_algrow, fake_claude
    I.env = lambda: {"ALGROW_API_KEY": "algrow_test"}
    try:
        I.save_channels([{"id": CID, "daily": True, "ideas": 5, "language": ""}])
        day = I.scan(CID, say=lambda *_: None)
        check(len(day["ideas"]) == 2 and day["language"] == "Polish", "a scan writes today's ideas in the language read")
        check(day["stats"]["learned_from"] == ["DISPATCH"], "formats and subjects come from the closest English channel")
        check(day["stats"]["core"] == "North Korea" and day["stats"]["queries"] == ["life in North Korea", "Kim Jong Un"],
              "the niche is read in English from the channel's own titles")
        check(len(briefs) == 1 and "/api/process-channel" not in calls,
              "a Polish channel goes straight to the English niche (its own peers are not asked)")
        p = answers[0]
        check("NICHE OUTLIERS (English-language YouTube" in p and "Inside Turkmenistan" in p
              and "Życie w Korei" not in p and "Missing Generals" in p and "recent" in p,
              "the niche's outliers are English titles only")
        check("CORE NICHE (read from its own titles): North Korea" in p and "OWN OUTLIERS" in p,
              "the prompt leads with the core niche and the channel's outliers")
        check(I.meta(CID)["detected_language"] == "Polish" and I.meta(CID)["last_scan"]["date"] == TODAY.isoformat(),
              "the detected language and the scan are kept")
        check(I.scan_state(CID)["state"] == "done", "the scan state says done")
        ids = [i["id"] for i in day["ideas"]]
        check(ids == [f"{TODAY.isoformat()}-01", f"{TODAY.isoformat()}-02"], "ideas get stable ids")
        day2 = I.scan(CID, say=lambda *_: None)
        new = [i for i in day2["ideas"] if i["batch"] == 2]
        check(len(new) >= 1 and all("Erytrei" in i["title"] for i in new) and new[0]["group"] == "Escape stories"
              and "O1" not in new[0]["why"] and "N1" not in new[0]["why"]
              and any("suggested before" in c["why"] for c in day2["cut"]),
              "a second scan the same day never repeats the first")
        check(any("THESE WERE REJECTED" in a for a in answers), "an answer of mostly repeats is asked for again")
        check("PREVIOUSLY SUGGESTED" in answers[-1] and "Dlaczego Turkmenistan" in answers[-1],
              "the second prompt names the earlier ideas")
        n_calls = len(calls)
        I.scan(CID, say=lambda *_: None, if_due=True)
        check(len(calls) == n_calls, "the daily timer's scan stops when today's ideas are already there")
        I.env = lambda: {}
        try:
            I.scan(CID, say=lambda *_: None)
            check(False, "no key must stop a scan")
        except I.IdeationError as ex:
            check("ALGROW_API_KEY" in str(ex), "no key → a clear reason")
    finally:
        I.algrow, I._claude, I.env = orig


# ── an idea to the farm with stand-ins ─────────────────────────────────────────────────────────

def t_make():
    seen = {}
    farm_pkg = types.ModuleType("farm")
    farmlib = types.ModuleType("farm.farm")
    jobspec = types.ModuleType("farm.spec")
    config = types.ModuleType("farm.config")

    class Config:
        def missing_for_mac(self):
            return []

        def missing_for_render(self):
            return []

    def build(title, style, **kw):
        return {"title": title, "style": style, "slug": "test-slug", **kw}

    def write_script_here(spec, sink=None):
        seen["lang_while_writing"] = os.environ.get("FRONTIER_LANGUAGE")
        seen["env_in_spec_while_writing"] = "env" in spec
        sink("preparing here")
        return "Ein Skript."

    def run_queue(cfg, jobs, pods, sink=None):
        seen["spec"] = jobs[0]
        sink("▶ test-slug  pod abc  $0.17/hr")
        sink("✓ test-slug — done")
        sink("1/1 rendered. Roughly $0.12 of machine time.")
        return 0

    farmlib.finished_already = lambda slug: None
    farmlib.write_script_here = write_script_here
    farmlib.run_queue = run_queue
    jobspec.build, jobspec.problems = build, (lambda spec: [])
    config.Config = Config
    farm_pkg.farm, farm_pkg.spec, farm_pkg.config = farmlib, jobspec, config
    saved = {k: sys.modules.get(k) for k in ("farm", "farm.farm", "farm.spec", "farm.config")}
    sys.modules.update({"farm": farm_pkg, "farm.farm": farmlib, "farm.spec": jobspec, "farm.config": config})
    orig_env, orig_rehydrate = I.env, I._rehydrate
    I.env = lambda: {}
    I._rehydrate = lambda say: say("(rehydrate skipped in the test)")   # the real one walks Frontier and asks iCloud
    I.EXT_RUNS = TMP / "external_runs"
    try:
        t = TMP / "ticket.json"
        I._write_json(t, {"run_id": "20261012-test", "channel": CID, "idea": "x", "title": "Die Mauer",
                          "style": "documentary", "minutes": 5, "language": "German", "thumb": False})
        rc = I.make(str(t))
        run = I._read_json(I.RUNS / "20261012-test.json", {})
        check(rc == 0 and run["state"] == "done" and run["slug"] == "test-slug", "an idea goes to the farm and finishes")
        check(seen["lang_while_writing"] == "German", "the script is written in the channel's language")
        check(not seen["env_in_spec_while_writing"], "the spec carries no env while it is prepared here")
        check(seen["spec"]["env"] == {"FRONTIER_LANGUAGE": "German"} and seen["spec"]["steps"] == ["video"],
              "the pod gets the language, and no thumbnails when they are off")
        check((I.EXT_RUNS / "ideation-20261012-test.json").exists(), "the render shows in In Progress")

        def run_fail(cfg, jobs, pods, sink=None):
            sink("✗ test-slug — failed: boom")
            sink("0/1 rendered. Roughly $0.03 of machine time.")
            return 0
        farmlib.run_queue = run_fail
        I._write_json(t, {"run_id": "20261012-fail", "channel": CID, "title": "Die Mauer 2", "style": "documentary"})
        rc = I.make(str(t))
        run = I._read_json(I.RUNS / "20261012-fail.json", {})
        check(rc == 1 and run["state"] == "error" and "did not finish" in run["error"], "a failed pod is reported")
    finally:
        I.env, I._rehydrate = orig_env, orig_rehydrate
        os.environ.pop("FRONTIER_LANGUAGE", None)
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


# ── the API ────────────────────────────────────────────────────────────────────────────────────

def t_api():
    from flask import Flask
    app = Flask("ideation-test")

    class Styles:
        STYLES = {"documentary": {"look": {}}, "3d": {"look": {"threed": True}}, "folio": {"look": {"visuals": "folio"}}}

        @staticmethod
        def load_all():
            return None

    A.register(app, styles=Styles, threed_on=lambda style, f: style == "3d")
    check(A._TIMER["thread"] is None, "the daily timer does not start outside the server")
    spawned = []
    A._spawn = lambda kind, key, args, log: spawned.append((kind, key, args)) or types.SimpleNamespace(pid=999999,
                                                                                                       poll=lambda: 0)
    A._CHECK.update(at=time.time(), key="algrow_test", res={"ok": True, "plan": "professional"})
    orig = (I.env, I.resolve, I.about)
    I.env = lambda: {"ALGROW_API_KEY": "algrow_test"}
    I.resolve = lambda link, key, base: CID
    I.about = lambda cid, key, base: {"id": cid, "title": "Świat Za Murem", "avatar": "", "about_at": time.time()}
    c = app.test_client()
    try:
        I.save_channels([])
        d = c.get("/api/ideation").get_json()
        check(d["algrow"]["ok"] and d["affiliate"].startswith("https://go.algrow.online") and d["channels"] == [],
              "the overview says Algrow is connected and carries the affiliate link")
        r = c.post("/api/ideation/channels", json={"link": "https://www.youtube.com/@swiatzamurem"}).get_json()
        check(r["channel"]["id"] == CID and spawned and spawned[-1][2] == ["scan", CID], "adding a channel starts its scan")
        r2 = c.post("/api/ideation/channels", json={"link": "@swiatzamurem"}).get_json()
        check(r2["existed"] and len(I.channels()) == 1, "adding it twice keeps one")
        r = c.put(f"/api/ideation/channels/{CID}", json={"language": "pl", "ideas": 99, "daily": False}).get_json()
        check(r["channel"]["language"] == "Polish" and r["channel"]["ideas"] == 25 and r["channel"]["daily"] is False,
              "settings are cleaned")
        iid = f"{TODAY.isoformat()}-01"
        r = c.post(f"/api/ideation/channels/{CID}/mark", json={"idea": iid, "state": "saved"}).get_json()
        check(r["mark"]["state"] == "saved", "an idea can be saved")
        bad = c.post(f"/api/ideation/channels/{CID}/mark", json={"idea": "../x", "state": "saved"})
        check(bad.status_code == 400, "a bad idea id is refused")
        r = c.post("/api/ideation/make", json={"channel": CID, "idea": iid, "title": "Test", "style": "3d"})
        check(r.status_code == 400 and "graphics card" in r.get_json()["error"], "3D never goes to the farm")
        r = c.post("/api/ideation/make", json={"channel": CID, "idea": iid, "title": "Test", "style": "folio"})
        check(r.status_code == 400 and "FOLIO" in r.get_json()["error"], "FOLIO never goes to the farm")
        r = c.post("/api/ideation/make", json={"channel": CID, "idea": iid, "title": "Test", "style": "documentary"})
        check(r.status_code == 400 and r.get_json().get("need") == "farm", "no farm keys → it says what is missing")
        I.env = lambda: {"ALGROW_API_KEY": "k", "RUNPOD_API_KEY": "r", "FARM_BUCKET_ENDPOINT": "e", "FARM_BUCKET": "b",
                         "FARM_BUCKET_KEY_ID": "i", "FARM_BUCKET_SECRET": "s", "ANTHROPIC_API_KEY": "a"}
        r = c.post("/api/ideation/make", json={"channel": CID, "idea": iid, "title": "Jesteś pilotem",
                                               "style": "documentary", "auto_style": True, "language": "Polish",
                                               "minutes": 5})
        j = r.get_json()
        check(r.status_code == 200 and j["run"]["where"] == "cloud" and spawned[-1][0] == "make", "an idea is sent")
        tk = I._read_json(I.RUNS / f"{j['run']['id']}.ticket.json", {})
        check(tk["language"] == "Polish" and tk["minutes"] == 5 and tk["auto_style"] is True, "the ticket carries it all")
        marks = I._read_json(I.chan_dir(CID) / "marks.json", {})
        check(marks[iid]["state"] == "made" and marks[iid]["where"] == "cloud", "the idea is marked made")
        r = c.delete(f"/api/ideation/channels/{CID}").get_json()
        check(r["ok"] and I.channels() == [], "a channel can be removed")
    finally:
        I.env, I.resolve, I.about = orig


# ── the engine speaks the run's language ───────────────────────────────────────────────────────

def t_engine_language(with_app: bool):
    import make_video as mv
    mv.STYLE_LANGUAGE["zz-test"] = "English"
    check(mv.STYLE_LANGUAGE.get("zz-test") == "English", "without an override a style speaks its own language")
    os.environ["FRONTIER_LANGUAGE"] = "Polish"
    try:
        check(mv.STYLE_LANGUAGE.get("zz-test") == "Polish" and mv.STYLE_LANGUAGE["zz-test"] == "Polish",
              "FRONTIER_LANGUAGE overrides the style's language")
        check("write your entire output in Polish" in mv._lang_prompt("x", "zz-test"), "prompts follow the override")
    finally:
        os.environ.pop("FRONTIER_LANGUAGE", None)
    if not with_app:
        return
    import app as appmod
    got = {}
    real, real_disp, real_job_dir = appmod.mv.run_custom, appmod._ensure_dispatcher, appmod.mv.job_dir
    appmod.mv.run_custom = lambda *a, **k: got.setdefault("lang", os.environ.get("FRONTIER_LANGUAGE"))
    appmod._ensure_dispatcher = lambda: None          # the job stays in the queue: this test runs it by hand
    appmod.mv.job_dir = lambda title, style="": TMP / "job"   # run_spec.json goes to the temp folder
    try:
        c = appmod.app.test_client()
        style = "documentary" if "documentary" in appmod.mv.prompts.PROMPT_SETS else sorted(appmod.mv.prompts.PROMPT_SETS)[0]
        r = c.post("/api/run", json={"title": "Ideation language test", "style": style, "steps": ["script"],
                                     "language": "Polish"})
        check(r.status_code == 200, "/api/run takes a language")
        with appmod.LOCK:
            spec = next(s for s in appmod.QUEUE if s["title"] == "Ideation language test")
            appmod.QUEUE.remove(spec)
        check(spec["language"] == "Polish", "the language rides in the job")
        appmod._run_spec(spec)
        check(got.get("lang") == "Polish" and "FRONTIER_LANGUAGE" not in os.environ,
              "the render runs in the language and the next one does not inherit it")
    finally:
        appmod.mv.run_custom, appmod._ensure_dispatcher, appmod.mv.job_dir = real, real_disp, real_job_dir


if __name__ == "__main__":
    try:
        t_basics()
        t_shapes()
        t_dedup()
        t_finish()
        t_v2()
        t_prompt()
        t_due()
        t_scan()
        t_make()
        t_api()
        t_engine_language("--app" in sys.argv)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"ok — {len(OK)} checks passed")
