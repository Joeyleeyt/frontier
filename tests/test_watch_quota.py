#!/usr/bin/env python3
"""tests/test_watch_quota.py — the footage watcher when Gemini's free quota is spent (Greg, 10-17: "Gemini's free quota
ran out … OpenLux returned empty answers … Algrow was then rate-limited", ~7 of 9 minutes spent on fallbacks).

    /usr/bin/python3 tests/test_watch_quota.py        all (offline, a second or two; nothing is really slept)

Offline: Gemini, OpenLux and Algrow are stand-ins answering the way Google's free tier does when its daily quota is gone
(HTTP 429 RESOURCE_EXHAUSTED, quotaId …PerDay…, RetryInfo "retryDelay"), every sleep is recorded instead of slept, and
the breakers' shared file goes to a temporary folder. youtube.py itself is not changed by this test.

  - the first video after the quota is gone goes to OpenLux at once — no wait for a quota that is gone for hours
  - Gemini is not asked again for the next video, nor by another Frontier on this computer (~/.frontier/breakers.json)
  - Google's 429 without a retry hint: the wait before the next lane takes the video stays at the overflow cap (45 s)
  - a per-minute 429 is not a day-long skip
  - OpenLux answering empty for one video hands that video to the next watcher
  with the quotas.py hook in youtube.py (_lane_order / _log_one; skipped until it is there):
  - a key known to be on the free tier and past 95 % of its 8 h is not asked at all — OpenLux first
  - OpenLux answering prose instead of a shot log hands the video to the next watcher (it used to end the video)
  - Google's per-day 429 without a retry hint rests Gemini until midnight Pacific, not for an hour
  - every usable answer counts its seconds of YouTube against the free day
"""

import json
import os
import shutil
import socket
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="frontier-watchquota-"))
os.environ["FRONTIER_BREAKERS_FILE"] = str(TMP / "breakers.json")
os.environ["FRONTIER_QUOTAS_FILE"] = str(TMP / "quotas.json")
os.environ["FRONTIER_OUTPUT"] = str(TMP / "output")
for k in ("GEMINI_API_KEY", "OPENLUX_API_KEY", "ALGROW_API_KEY"):
    os.environ[k] = "test-" + k.lower()
for k in ("WAVESPEED_API_KEY", "KIE_API_KEY", "YT_ANALYST", "YT_FOCUS_ANALYST", "CUSTOM_WATCH_URL"):
    os.environ[k] = ""
os.environ["GEMINI_MODEL"] = "gemini-3.7-flash"
os.environ["OPENLUX_MODEL"] = "gemini-3.7-flash"

import requests                                             # noqa: E402

NET = []


def _blocked(*a, **k):
    NET.append(repr(a[:3])[:160])
    raise OSError("network blocked in tests/test_watch_quota.py")


requests.Session.request = _blocked
socket.socket.connect = _blocked

import youtube                                              # noqa: E402

SLEPT = []
youtube.time.sleep = lambda s: SLEPT.append(float(s))
SHOTS = json.dumps({"shots": [{"start": 0, "end": 4.5, "shows": "a cargo ship leaving port", "kind": "footage",
                               "quality": "good"}]})
QUOTA_DAY = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message":
             "You exceeded your current quota, please check your plan and billing details. Quota exceeded for metric: "
             "generativelanguage.googleapis.com/generate_content_free_tier_requests, limit: 250",
             "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [
                 {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]},
                 {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "29709s"}]}}


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


class R:
    def __init__(self, status=200, data=None):
        self.status_code, self._data = status, data
        self.text = json.dumps(data or {})
        self.ok = status < 400
        self.headers = {}

    def json(self):
        return self._data


class Web:
    """Gemini (googleapis), OpenLux and Algrow, by host."""

    def __init__(self, gemini, openlux=None):
        self.gemini, self.openlux, self.calls = gemini, openlux or (lambda: R(200, _answer(SHOTS))), []

    def post(self, url, headers=None, json=None, timeout=None, allow_redirects=True, **k):
        if "googleapis.com" in url:
            self.calls.append("gemini")
            return self.gemini()
        if "openlux" in url:
            self.calls.append("openlux")
            return self.openlux()
        if "algrow" in url:
            self.calls.append("algrow")
            return R(200, {"job_id": "j1"})
        raise AssertionError(f"unexpected POST {url}")


def _answer(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


def fresh(web):
    youtube._BREAKERS.clear()
    youtube._WATCH_429.clear()
    (TMP / "breakers.json").unlink(missing_ok=True)
    (TMP / "quotas.json").unlink(missing_ok=True)
    os.environ.pop("GEMINI_TIER", None)
    try:
        import quotas                                       # this process's unusable-answer counts start again too
        quotas._BAD.clear()
        quotas._REST.clear()
    except ImportError:                                     # pragma: no cover
        pass
    SLEPT.clear()
    youtube.requests.post = web.post
    youtube._algrow_log = lambda url, prompt: (web.calls.append("algrow"), SHOTS)[1]
    return web


def watch(vid):
    work = TMP / "work"
    (work / "catalog").mkdir(parents=True, exist_ok=True)
    return youtube._log_one(vid, work, "log every shot", prefer="gemini")


def test_quota_gone_goes_to_openlux_at_once():
    web = fresh(Web(lambda: R(429, QUOTA_DAY)))
    d = watch("aaaaaaaaaaa")
    check(d["shots"][0]["shows"].startswith("a cargo ship"), "the video is watched")
    check(web.calls == ["gemini", "openlux"], f"Gemini once, then OpenLux: {web.calls}")
    check(sum(SLEPT) == 0, f"no wait for a quota gone for 8 h (slept {SLEPT})")
    left = youtube.breaker("gemini").quota_left()
    check(29000 < left <= 29709, f"Gemini skipped until Google said ({left:.0f} s)")
    shared = json.loads((TMP / "breakers.json").read_text())
    check(float((shared.get("gemini") or {}).get("until") or 0) > time.time() + 29000, f"shared: {shared}")
    watch("bbbbbbbbbbb")
    check(web.calls == ["gemini", "openlux", "openlux"], f"the next video never asks Gemini: {web.calls}")
    youtube._BREAKERS.clear()                               # another Frontier on this computer (a new process)
    watch("ccccccccccc")
    check(web.calls[-1] == "openlux" and web.calls.count("gemini") == 1, f"…nor does another Frontier: {web.calls}")


def test_quota_without_hint_waits_at_most_the_cap():
    no_hint = json.loads(json.dumps(QUOTA_DAY))
    no_hint["error"]["details"] = no_hint["error"]["details"][:1]
    web = fresh(Web(lambda: R(429, no_hint)))
    watch("ddddddddddd")
    check(web.calls[-1] == "openlux", f"OpenLux took it: {web.calls}")
    check(sum(SLEPT) <= 45.0 + 2.0, f"at most the overflow cap before the next lane (slept {sum(SLEPT):.0f} s)")
    check(youtube.breaker("gemini").quota_left() > 0, "a per-day quota is skipped, hint or not")
    print(f"      (no retry hint: {sum(SLEPT):.0f} s waited once, then Gemini skipped for "
          f"{youtube.breaker('gemini').quota_left() / 60:.0f} min)")


def test_per_minute_429_is_not_a_day():
    per_min = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded for metric: "
               "generate_content_free_tier_requests per minute",
               "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "20s"}]}}
    web = fresh(Web(lambda: R(429, per_min)))
    watch("eeeeeeeeeee")
    check(youtube.breaker("gemini").quota_left() == 0, "a per-minute limit is not a spent day")
    check(web.calls[-1] == "openlux", f"the video still got watched: {web.calls}")


def test_openlux_empty_answer_goes_on():
    web = fresh(Web(lambda: R(429, QUOTA_DAY), openlux=lambda: R(200, {"candidates": []})))
    d = watch("fffffffffff")
    check(web.calls == ["gemini", "openlux", "algrow"], f"empty OpenLux -> Algrow takes this video: {web.calls}")
    check(d["shots"], "watched")


def _hooked() -> bool:
    import inspect
    try:
        return "quotas" in inspect.getsource(youtube._log_one)
    except (OSError, TypeError):
        return False


def hook_test(fn):
    def run():
        if not _hooked():
            print(f"      (skipped: the quotas.py hook is not in youtube.py yet)")
            return
        fn()
    run.__name__ = fn.__name__
    return run


@hook_test
def test_hook_free_key_past_budget_not_asked():
    import quotas
    web = fresh(Web(lambda: R(200, _answer(SHOTS))))
    os.environ["GEMINI_TIER"] = "free"
    quotas.record("gemini", 7.8 * 3600)
    watch("ggggggggggg")
    check(web.calls == ["openlux"], f"Gemini not asked at all, OpenLux first: {web.calls}")


@hook_test
def test_hook_unparsable_openlux_goes_on():
    import quotas
    web = fresh(Web(lambda: R(429, QUOTA_DAY), openlux=lambda: R(200, _answer("Here are the shots I found: a ship."))))
    d = watch("hhhhhhhhhhh")
    check(web.calls == ["gemini", "openlux", "algrow"] and d["shots"], f"prose from OpenLux -> Algrow: {web.calls}")
    check(quotas._BAD.get("openlux") == 1, f"counted as one unusable answer ({quotas._BAD})")


@hook_test
def test_hook_day_quota_rests_till_midnight():
    import quotas
    no_hint = json.loads(json.dumps(QUOTA_DAY))
    no_hint["error"]["details"] = no_hint["error"]["details"][:1]
    web = fresh(Web(lambda: R(429, no_hint)))
    watch("iiiiiiiiiii")                                    # (Gemini asked a few times within the 45 s cap)
    asked = web.calls.count("gemini")
    youtube._BREAKERS.clear()                               # an hour later the breaker's own skip is over …
    (TMP / "breakers.json").unlink(missing_ok=True)
    SLEPT.clear()
    watch("jjjjjjjjjjj")
    check(web.calls.count("gemini") == asked and web.calls[-1] == "openlux" and sum(SLEPT) == 0,
          f"… quotas still rests Gemini till midnight: {web.calls}")
    check(not quotas.allow("gemini", now=quotas.next_midnight() - 60), "until midnight Pacific")


@hook_test
def test_hook_counts_seconds():
    import quotas
    long_log = json.dumps({"shots": [{"start": "0:00", "end": "2:30", "shows": "a ship", "kind": "footage"}]})
    fresh(Web(lambda: R(200, _answer(long_log))))
    watch("kkkkkkkkkkk")
    check(quotas.status()["gemini"]["used_h"] == round(150 / 3600, 2), f"150 s counted: {quotas.status()}")


TESTS = [test_quota_gone_goes_to_openlux_at_once, test_quota_without_hint_waits_at_most_the_cap,
         test_per_minute_429_is_not_a_day, test_openlux_empty_answer_goes_on,
         test_hook_free_key_past_budget_not_asked, test_hook_unparsable_openlux_goes_on,
         test_hook_day_quota_rests_till_midnight, test_hook_counts_seconds]


def main() -> int:
    failed = 0
    for t in TESTS:
        t0 = time.time()
        try:
            t()
            print(f"ok    {t.__name__} ({time.time() - t0:.1f} s)")
        except Exception:                                   # noqa: BLE001
            failed += 1
            print(f"FAIL  {t.__name__}")
            traceback.print_exc()
    if NET:
        failed += 1
        print(f"FAIL  a network call was attempted: {NET[:3]}")
    print(f"\n{len(TESTS) - failed}/{len(TESTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    code = 1
    try:
        code = main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(code)
