#!/usr/bin/env python3
"""tests/test_quotas.py — the footage watchers' day account (quotas.py): a fallback chosen knowingly, not by trying.

    /usr/bin/python3 tests/test_quotas.py        all (offline, under a second; time is simulated)

  - a key known to be on Gemini's free tier is asked until 95 % of its 8 h of YouTube a day, then goes last
  - an unknown or paid key is never held back by the guess; GEMINI_TIER=paid never, =free always
  - Google's per-day 429 marks the key free and rests it until midnight Pacific (or a longer hint); a new day starts over
  - each key has its own row (a test's fake key never touches the real one); only YouTube links count
  - three unusable answers in a row (OpenLux's empty / prose answers) rest a lane 10 min; a usable one resets the count
  - a per-minute 429, a timeout or a 5xx is not counted here (youtube.py's backoff and breakers)
  - next_lane: the lanes that may be asked first, the resting ones last; why() says why
  - seconds_of: the stretch, else the shot log's last end; status() for Models & Keys
  - a second process sees the same day account (the file), not this one's unusable-answer rests; a broken file never
    stops a lane
"""

import importlib
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="frontier-quotas-"))
os.environ["FRONTIER_QUOTAS_FILE"] = str(TMP / "quotas.json")
os.environ["GEMINI_API_KEY"] = "test-gemini-key-1"
os.environ["OPENLUX_API_KEY"] = "test-openlux-key"
os.environ["ALGROW_API_KEY"] = "test-algrow-key"
for k in ("GEMINI_TIER", "GEMINI_FREE_VIDEO_H", "WAVESPEED_API_KEY", "KIE_API_KEY", "CUSTOM_WATCH_API_KEY"):
    os.environ.pop(k, None)

import quotas as Q                                          # noqa: E402

NOON = 1792605600.0                    # 2026-10-21 11:00 Pacific (18:00 UTC)
DAY_429 = ("Gemini HTTP 429 (quota spent per day, retry in 29709 s): {\"error\": {\"code\": 429, \"message\": "
           "\"You exceeded your current quota\", \"status\": \"RESOURCE_EXHAUSTED\"}}")


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def fresh():
    Q.FILE.unlink(missing_ok=True)
    for k in ("GEMINI_TIER", "GEMINI_FREE_VIDEO_H"):
        os.environ.pop(k, None)
    os.environ["GEMINI_API_KEY"] = "test-gemini-key-1"


def test_free_day_budget():
    fresh()
    check(Q.day_of(NOON) == "2026-10-21", Q.day_of(NOON))
    Q.bad_answer("gemini", DAY_429, 29709, now=NOON - 86400)           # yesterday: this key hit its day quota
    Q.record("gemini", 7.5 * 3600, now=NOON)
    check(Q.allow("gemini", now=NOON), "7.5 h of 8: still asked")
    Q.record("gemini", 0.2 * 3600, now=NOON + 60)
    check(not Q.allow("gemini", now=NOON + 120), "past 95 % of the free day: goes last")
    check(Q.next_lane(["gemini", "openlux", "algrow"], now=NOON + 120) == ["openlux", "algrow", "gemini"], "order")
    w = Q.why("gemini", now=NOON + 120)
    check("8 h" in w and "7.7" in w, w)
    tomorrow = Q.next_midnight(NOON) + 60
    check(Q.allow("gemini", now=tomorrow), "a new Pacific day: asked again")
    Q.record("gemini", 600, now=tomorrow)
    check(Q.status(now=tomorrow)["gemini"]["used_h"] == round(600 / 3600, 2), "the new day counts from 0")


def test_unknown_or_paid_key_not_held_back():
    fresh()
    Q.record("gemini", 9 * 3600, now=NOON)
    check(Q.allow("gemini", now=NOON + 1), "an unknown key: never held back by a guess")
    os.environ["GEMINI_TIER"] = "free"
    check(not Q.allow("gemini", now=NOON + 1), "GEMINI_TIER=free: the budget holds")
    os.environ["GEMINI_TIER"] = "paid"
    Q.bad_answer("gemini", DAY_429, now=NOON)                          # marks it free in the file ...
    check(Q.allow("gemini", now=Q.next_midnight(NOON) + 10), "... but GEMINI_TIER=paid never holds it back")


def test_day_quota_rests_until_midnight():
    fresh()
    kind = Q.bad_answer("gemini", "Gemini HTTP 429 (quota spent per day, retry in 0 s): {\"error\": 429}", 0, now=NOON)
    check(kind == "day", kind)
    check(not Q.allow("gemini", now=NOON + 3600), "spent: resting")
    check(not Q.allow("gemini", now=Q.next_midnight(NOON) - 5), "until midnight Pacific, not an hour")
    check(Q.allow("gemini", now=Q.next_midnight(NOON) + 5), "back after midnight Pacific")
    check(Q.status(now=NOON)["gemini"]["free"] is True, "the key is now known to be free")
    fresh()
    Q.bad_answer("gemini", DAY_429, 40 * 3600, now=NOON)                # a hint longer than the day wins
    check(not Q.allow("gemini", now=Q.next_midnight(NOON) + 5), "a longer hint")


def test_new_key_new_account():
    fresh()
    Q.bad_answer("gemini", DAY_429, now=NOON)
    os.environ["GEMINI_API_KEY"] = "test-gemini-key-2"
    check(Q.allow("gemini", now=NOON + 1), "another key: its own account")
    Q.record("gemini", 120, now=NOON + 2)
    os.environ["GEMINI_API_KEY"] = "test-gemini-key-1"
    check(not Q.allow("gemini", now=NOON + 3), "the first key's row was not touched by the second")
    check("test-gemini" not in Q.FILE.read_text(), "no key is written, only a hash")


def test_only_youtube_counts():
    fresh()
    os.environ["GEMINI_TIER"] = "free"
    Q.record("gemini", 10 * 3600, youtube=False, now=NOON)
    check(Q.allow("gemini", now=NOON + 1), "an uploaded Archive film is not YouTube video")


def test_unusable_answers_rest_a_lane():
    fresh()
    Q._BAD.clear()
    Q._REST.clear()
    for i in range(2):
        check(Q.bad_answer("openlux", "OpenLux said: {'candidates': []}", now=NOON + i) == "unusable", "counted")
    check(Q.allow("openlux", now=NOON + 3), "two in a row: still asked")
    Q.record("openlux", 300, now=NOON + 4)
    Q.bad_answer("openlux", "openlux: the shot log did not parse: Here are the shots", now=NOON + 5)
    Q.bad_answer("openlux", "OpenLux: answer was not JSON", now=NOON + 6)
    check(Q.allow("openlux", now=NOON + 7), "a usable answer reset the count")
    Q.bad_answer("openlux", "OpenLux said: empty", now=NOON + 8)
    check(not Q.allow("openlux", now=NOON + 9), "three in a row: resting")
    check(Q.allow("openlux", now=NOON + 8 + 601), "10 min later: asked again")


def test_rate_limit_and_other_errors():
    fresh()
    Q._BAD.clear()
    Q._REST.clear()
    for msg in ("algrow analyze HTTP 429: too many requests", "OpenLux HTTP 429: busy", "ReadTimeout",
                "OpenLux HTTP 502: bad gateway", "Gemini HTTP 403: API key not valid",
                "Gemini HTTP 429 (retry in 20 s): Quota exceeded for metric ... per minute"):
        check(Q.bad_answer("openlux", msg, 20, now=NOON) == "", f"not counted here: {msg}")
    check(Q.allow("openlux", now=NOON + 1) and Q.allow("algrow", now=NOON + 1), "youtube.py's backoff handles those")


def test_seconds_and_status():
    check(Q.seconds_of((30.0, 95.5), None) == 65.5, "a stretch")
    log = {"shots": [{"start": "0:00", "end": "1:05"}, {"start": "2:00", "end": "2:30.5"}, {"start": 3, "end": "x"}]}
    check(Q.seconds_of(None, log) == 150.5, Q.seconds_of(None, log))
    check(Q.seconds_of(None, {"shots": []}) == 0.0, "nothing")
    fresh()
    Q.record("gemini", 3600, now=NOON)
    s = Q.status(now=NOON)
    check(s["gemini"]["used_h"] == 1.0 and s["gemini"]["budget_h"] == 8.0 and s["gemini"]["back"] > NOON, s)
    check("openlux" in s and "kie" not in s, "only lanes with a key")


def test_shared_and_broken_file():
    fresh()
    Q.bad_answer("gemini", DAY_429, now=NOON)
    for i in range(3):
        Q.bad_answer("openlux", "OpenLux said: empty", now=NOON + i)
    check(not Q.allow("openlux", now=NOON + 4), "this process rests OpenLux")
    other = importlib.reload(importlib.import_module("quotas"))   # another Frontier: a fresh module, the same file
    check(not other.allow("gemini", now=NOON + 1), "another process sees the spent day")
    check(other.allow("openlux", now=NOON + 5), "… but not this process's unusable-answer rest")
    Q.FILE.write_text("{not json")
    check(other.allow("gemini", now=NOON + 1), "a broken file never stops a lane")
    other.record("gemini", 60, now=NOON + 2)
    check(other.status(now=NOON + 2)["gemini"]["used_h"] > 0, "and is written again")


def test_file_set_after_import():
    fresh()
    later = TMP / "later" / "q.json"
    os.environ["FRONTIER_QUOTAS_FILE"] = str(later)            # a test's setUp, after quotas was imported
    try:
        Q.bad_answer("gemini", DAY_429, now=NOON)
        check(later.exists() and not Q.FILE.exists(), "the env set after the import is used")
        pinned = TMP / "pinned.json"
        saved, Q.FILE = Q.FILE, pinned                         # a test that patches quotas.FILE wins over the env
        try:
            Q.record("gemini", 60, now=NOON)
            check(pinned.exists(), "a patched FILE wins")
        finally:
            Q.FILE = saved
    finally:
        os.environ["FRONTIER_QUOTAS_FILE"] = str(TMP / "quotas.json")


TESTS = [test_free_day_budget, test_unknown_or_paid_key_not_held_back, test_day_quota_rests_until_midnight,
         test_new_key_new_account, test_only_youtube_counts, test_unusable_answers_rest_a_lane,
         test_rate_limit_and_other_errors, test_seconds_and_status, test_shared_and_broken_file,
         test_file_set_after_import]


def main() -> int:
    failed = 0
    for t in TESTS:
        t0 = time.time()
        try:
            t()
            print(f"ok    {t.__name__} ({time.time() - t0:.2f} s)")
        except Exception:                                   # noqa: BLE001
            failed += 1
            print(f"FAIL  {t.__name__}")
            traceback.print_exc()
    print(f"\n{len(TESTS) - failed}/{len(TESTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    code = 1
    try:
        code = main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(code)
