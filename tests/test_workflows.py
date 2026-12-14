#!/usr/bin/env python3
"""tests/test_workflows.py — Workflows (workflows.py, workflows_api.py), offline.

    python3 tests/test_workflows.py

The graph checks, the schedule (once a day, catch-up only for days the workflow was already armed, one firing across
every Frontier on the computer), the runner (each block gets what the one before it returned; a failed block skips
the rest), the four built-in blocks against stand-in routes, and the API. No network, no Claude, nothing spent; the
data lives in temporary folders deleted at the end.
"""

import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
TMP = Path(tempfile.mkdtemp(prefix="frontier-workflows-test-"))
os.environ["FRONTIER_WORKFLOWS_DIR"] = str(TMP / "workflows")
os.environ["FRONTIER_IDEATION_DIR"] = str(TMP / "ideation")
os.environ.pop("FRONTIER_LANGUAGE", None)

import requests                                                  # noqa: E402


def _no_network(*a, **k):
    raise AssertionError(f"a network call slipped through: {a[:1]}")


requests.get = requests.post = requests.request = _no_network

from flask import Flask, jsonify, request                       # noqa: E402

import ideation as I                                             # noqa: E402
import workflows as W                                            # noqa: E402
import workflows_api as WA                                       # noqa: E402

OK = []
CID = "UCwc0On6GS_XBwf9toPCsL2g"
TODAY = dt.date.today()


def check(cond, what):
    if not cond:
        raise AssertionError(what)
    OK.append(what)


def wait_run(rid, timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = W.load_run(rid)
        if r and r.get("state") != "running":
            return r
        time.sleep(0.05)
    raise AssertionError(f"run {rid} did not finish")


# ── an app with stand-in routes for the blocks to call ─────────────────────────────────────────

CALLS = []
app = Flask("workflows-test")


@app.post("/api/run")
def fake_run():
    d = request.get_json()
    CALLS.append(("run", d))
    return jsonify(queued=[{"slug": "the-slug", "title": d["title"]}])


@app.post("/api/ideation/make")
def fake_make():
    d = request.get_json()
    CALLS.append(("make", d))
    return jsonify(run={"id": "20261012-abc", "slug": "the-slug", "where": "cloud"})


SCAN_BODIES = []


@app.post("/api/ideation/channels/<cid>/scan")
def fake_scan(cid):
    CALLS.append(("scan", cid))
    SCAN_BODIES.append(request.get_json(silent=True) or {})
    I._write_json(I.chan_dir(cid) / "scan.json", {"state": "running", "started": time.time()})
    day = I._read_json(I.day_file(cid, I.today()), None) or {"date": I.today(), "ideas": []}
    day["ideas"].append({"id": f"{I.today()}-{len(day['ideas']) + 1:02d}", "title": "Fresh idea", "verdict": "bet",
                         "score": 9, "why": "w", "story": "s", "language": "Polish"})
    I._write_json(I.day_file(cid, I.today()), day)
    I._write_json(I.chan_dir(cid) / "scan.json", {"state": "done", "finished": time.time() + 1})
    return jsonify(scan={"state": "queued"})


@app.post("/api/ideation/channels/<cid>/mark")
def fake_mark(cid):
    CALLS.append(("mark", request.get_json()))
    return jsonify(mark={"state": "made"})


WA.register(app)
check(WA._CLOCK["thread"] is None, "the clock does not start outside the server")


def seed_channel():
    I.save_channels([{"id": CID, "daily": True, "style": "north-korea-pl", "minutes": 30}])
    I._write_json(I.chan_dir(CID) / "meta.json", {"title": "Świat Za Murem", "detected_language": "Polish"})
    I._write_json(I.day_file(CID, I.today()), {"date": I.today(), "ideas": [
        {"id": f"{I.today()}-01", "title": "A swing", "verdict": "swing", "score": 20, "why": "w1", "story": "s1",
         "language": "Polish"},
        {"id": f"{I.today()}-02", "title": "Jesteś pilotem Kim Dzong Una", "verdict": "bet", "score": 9.9,
         "why": "Doubles down", "story": "The pilots.", "language": "Polish", "double_down": {"x": 3.5}},
        {"id": f"{I.today()}-03", "title": "Linked one", "verdict": "bet", "score": 5, "why": "w3", "story": "s3",
         "language": "Polish", "linked": {"x": 4.2}},
    ]})


# ── the graph ──────────────────────────────────────────────────────────────────────────────────

def t_graph():
    check([t["type"] for t in W.types()][:4] == ["trigger.schedule", "ideation.scan", "ideation.pick", "video.make"],
          "the palette lists the blocks in working order")
    seed_channel()
    w = W.create("", "daily-video")
    types = [n["type"] for n in w["nodes"]]
    make = next(n for n in w["nodes"] if n["type"] == "video.make")
    scan = next(n for n in w["nodes"] if n["type"] == "ideation.scan")
    check(types == ["trigger.schedule", "ideation.scan", "ideation.pick", "video.make"] and len(w["edges"]) == 3,
          "the daily template is a ready chain")
    check(scan["config"]["channel"] == CID and make["config"]["style"] == "north-korea-pl"
          and make["config"]["minutes"] == 30 and make["config"]["where"] == "cloud",
          "the template starts from the first Ideation channel and its style")
    for bad, why in ((w["edges"] + [{"from": "n4", "to": "n2"}], "one link"),
                     ([{"from": "n2", "to": "n1"}], "right dot"),
                     ([{"from": "n1", "to": "n9"}], "not there")):
        try:
            W.clean(w, {"edges": bad})
            check(False, f"refused: {why}")
        except ValueError as ex:
            check(why in str(ex), f"a bad link is refused ({why})")
    try:
        W.clean(w, {"nodes": [{"id": "n1", "type": "nope.block"}]})
        check(False, "unknown blocks are refused")
    except ValueError as ex:
        check("unknown block" in str(ex), "an unknown block is refused")
    loop = {"nodes": [{"id": "a1", "type": "ideation.scan"}, {"id": "nb", "type": "ideation.pick"},
                      {"id": "nc", "type": "video.make"}]}
    loop["nodes"][0]["id"] = "na"
    w2 = W.clean(w, loop)
    try:
        W._no_cycle([{"from": "na", "to": "nb"}, {"from": "nb", "to": "nc"}, {"from": "nc", "to": "na"}])
        check(False, "loops are refused")
    except ValueError as ex:
        check("loop" in str(ex), "a loop is refused")
    c = W.clean(w, {"nodes": [{"id": "n1", "type": "video.make", "config": {"minutes": 500, "where": "moon"}},
                              {"id": "n2", "type": "trigger.schedule", "config": {"time": "25:99", "days": [9, 3]}}]})
    mk, sc = c["nodes"][0]["config"], c["nodes"][1]["config"]
    check(mk["minutes"] == 60 and mk["where"] == "cloud" and sc["time"] == "08:00" and sc["days"] == [3],
          "block settings are cleaned to what the fields allow")
    check(c["edges"] == [] and len(w2["nodes"]) == 3, "links to deleted blocks go with them")


# ── the schedule ───────────────────────────────────────────────────────────────────────────────

def t_schedule():
    w = W.create("", "daily-video")
    at = lambda h, m=0: dt.datetime.combine(TODAY, dt.time(h, m))
    check(W.schedule_text(w) == "Every day at 08:00", "the schedule reads like a sentence")
    old = dict(w, armed=time.time() - 3 * 86400)
    check(W.due(old, at(7, 59)) == [] and W.due(old, at(8, 0)) == ["n1"] and W.due(old, at(15)) == ["n1"],
          "it is due from its time on — later too, when the computer was off")
    check(W.due(w, at(23, 59)) == [] or time.localtime().tm_hour < 8,
          "a workflow made after today's time starts next time, not at once")
    nocatch = W.clean(old, {"nodes": [dict(n, config=dict(n["config"], catch_up=False)) if n["type"] == "trigger.schedule"
                                      else n for n in old["nodes"]]})
    nocatch["armed"] = time.time() - 3 * 86400
    check(W.due(nocatch, at(8, 20)) == ["n1"] and W.due(nocatch, at(9, 0)) == [],
          "without catch-up only the half hour after its time counts")
    weekdays = W.clean(old, {"nodes": [dict(n, config=dict(n["config"], days=[1, 2, 3, 4, 5]))
                                       if n["type"] == "trigger.schedule" else n for n in old["nodes"]]})
    weekdays["armed"] = time.time() - 3 * 86400
    check(W.schedule_text(weekdays) == "Mon–Fri at 08:00", "weekdays read as Mon–Fri")
    saturday = dt.datetime.combine(TODAY + dt.timedelta(days=(5 - TODAY.weekday()) % 7), dt.time(9, 0))
    check(W.due(weekdays, saturday) == [], "a weekday schedule sleeps on Saturday")
    check(W.claim(old, ["n1"], TODAY.isoformat()) == ["n1"] and W.claim(old, ["n1"], TODAY.isoformat()) == [],
          "a start block fires once a day, whichever Frontier sees it first")
    check(W.due(old, at(16)) == [], "after firing it waits for tomorrow")
    off = dict(old, enabled=False)
    check(W.due(off, at(9)) == [], "a switched-off workflow never fires")
    re_on = W.clean(off, {"enabled": True})
    check(float(re_on["armed"]) > time.time() - 5, "switching it on again arms it from now")


# ── running ────────────────────────────────────────────────────────────────────────────────────

def t_runner():
    seen = []
    W.register_node("test.source", {"label": "Source", "group": "Test", "inputs": 0, "outputs": 1,
                                    "fields": [{"key": "v", "label": "V", "kind": "text", "default": "x"}]},
                    lambda cfg, inp, ctx: {"value": cfg["v"], "note": "made a value"})
    W.register_node("test.double", {"label": "Double", "group": "Test"},
                    lambda cfg, inp, ctx: seen.append(inp) or {"value": inp["value"] * 2})
    W.register_node("test.fail", {"label": "Fail", "group": "Test"},
                    lambda cfg, inp, ctx: (_ for _ in ()).throw(W.StepError("this block says no")))
    w = W.create("Runner")
    w = W.save(W.clean(w, {"nodes": [{"id": "n1", "type": "test.source", "config": {"v": "ab"}},
                                     {"id": "n2", "type": "test.double"}, {"id": "n3", "type": "test.fail"},
                                     {"id": "n4", "type": "test.double"}],
                           "edges": [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n3"},
                                     {"from": "n3", "to": "n4"}]}))
    r = wait_run(W.start(w, "manual")["id"])
    st = {s["node"]: s for s in r["steps"]}
    check(seen and seen[0]["value"] == "ab" and st["n2"]["output"]["value"] == "abab",
          "each block gets what the block before it returned")
    check(st["n1"]["note"] == "made a value" and st["n3"]["state"] == "error"
          and st["n3"]["error"] == "this block says no" and st["n4"]["state"] == "skipped",
          "a failed block stops the chain after it, in words")
    check(r["state"] == "error" and r["error"] == "this block says no", "the run says why it failed")

    def slow(cfg, inp, ctx):
        ctx.stop.wait(10)
        if ctx.stop.is_set():
            raise W.StepError("stopped")
        return {}
    W.register_node("test.slow", {"label": "Slow", "group": "Test", "inputs": 0}, slow)
    w2 = W.save(W.clean(W.create("Slow"), {"nodes": [{"id": "n1", "type": "test.slow"}]}))
    run = W.start(w2, "manual")
    time.sleep(0.2)
    check(W.running(w2["id"]) is not None, "a running run is known")
    W.stop(run["id"])
    r2 = wait_run(run["id"])
    check(r2["state"] == "stopped", "Stop stops a run")


# ── the built-in blocks against stand-in routes ────────────────────────────────────────────────

class Ctx:
    def __init__(self):
        import threading
        self.client, self.stop, self.lines = app.test_client(), threading.Event(), []

    def say(self, line):
        self.lines.append(line)


def t_blocks():
    seed_channel()
    ctx = Ctx()
    out = WA._run_scan({"channel": CID, "fresh": False}, {}, ctx)
    check(out["ideas"] == 3 and out["added"] == 0 and not [c for c in CALLS if c[0] == "scan"],
          "a scan block uses this morning's ideas when they are there")
    out = WA._run_scan({"channel": CID, "fresh": True}, {}, ctx)
    check(out["added"] == 1 and ("scan", CID) in CALLS, "“Always write new ideas” scans again and waits for it")
    CALLS.clear()
    out = WA._run_scan({"channel": CID, "fresh": False, "instructions": "Only the Kim family."}, {}, ctx)
    check(("scan", CID) in CALLS and out["added"] == 1 and SCAN_BODIES[-1] == {"extra": "Only the Kim family."},
          "a scan block with extra instructions writes a new batch that follows them")
    try:
        WA._run_scan({"channel": ""}, {}, ctx)
        check(False, "a scan without a channel fails")
    except W.StepError as ex:
        check("channel" in str(ex), "a scan block without a channel says so")
    seed_channel()
    best = WA._run_pick({"strategy": "best"}, {"channel": CID}, ctx)
    check(best["title"] == "Jesteś pilotem Kim Dzong Una" and best["idea"].endswith("-02"),
          "the top-ranked BET is picked over a higher-scored swing")
    lk = WA._run_pick({"strategy": "linked"}, {"channel": CID}, ctx)
    check(lk["title"] == "Linked one", "“what blew up on a linked channel” picks that idea")
    seen_cmd, real_run = [], WA.subprocess.run

    class _Done:
        stdout = 'PICK {"id": "x-01", "title": "Instructed pick", "reason": "followed the instructions"}\n'

    WA.subprocess.run = lambda cmd, **k: (seen_cmd.append(cmd), _Done())[1]
    try:
        ins = WA._run_pick({"strategy": "linked", "instructions": "Prefer stories about women."}, {"channel": CID}, ctx)
    finally:
        WA.subprocess.run = real_run
    cmd = seen_cmd[0]
    check(ins["title"] == "Instructed pick" and cmd[cmd.index("--strategy") + 1] == "linked"
          and cmd[cmd.index("--extra") + 1] == "Prefer stories about women.",
          "a pick with extra instructions asks Claude (keeping its strategy) and hands them over")
    marks = I.chan_dir(CID) / "marks.json"
    I._write_json(marks, {f"{I.today()}-02": {"state": "made"}, f"{I.today()}-03": {"state": "dismissed"}})
    again = WA._run_pick({"strategy": "best"}, {"channel": CID}, ctx)
    check(again["title"] == "A swing", "made and dismissed ideas are skipped")
    I._write_json(marks, {})
    CALLS.clear()
    made = WA._run_make({"style": "documentary|auto", "minutes": 30, "where": "local", "language": "",
                         "thumbs": True, "extra": "Calm, factual tone."},
                        {**best, "avatar_id": "marcus", "offer": "iron-pan-book"}, ctx)
    kind, p = CALLS[0]
    check(kind == "run" and p["title"] == best["title"] and p["minutes"] == 30 and p["language"] == "Polish"
          and p["auto_style"] is True and "thumbnail" in p["steps"], "a local video goes through /api/run")
    check(p["extra"].startswith("Calm, factual tone.") and "The story: The pilots." in p["extra"]
          and p["avatar_id"] == "marcus" and p["offer"] == "iron-pan-book", "the defaults, the story and the presenter ride along")
    check(made["slug"] == "the-slug" and CALLS[1][0] == "mark" and CALLS[1][1]["state"] == "made",
          "the idea is marked made")
    CALLS.clear()
    cl = WA._run_make({"style": "north-korea-pl", "minutes": 20, "where": "cloud", "language": "", "thumbs": False},
                      {"title": "From a plan", "style": "documentary", "minutes": 12, "avatar_id": "rosa",
                       "offer": "x"}, ctx)
    kind, p = CALLS[0]
    check(kind == "make" and p["style"] == "documentary" and p["minutes"] == 12 and p["avatar_id"] == "rosa"
          and p["channel"] == "" and p["thumb"] is False, "a cloud video: the title's own style and length win")
    check(cl["where"] == "cloud" and cl["run_id"] and "ignores the product" in cl["note"],
          "the cloud says it renders without the product")
    try:
        WA._run_make({}, {}, ctx)
        check(False, "no title fails")
    except W.StepError as ex:
        check("title" in str(ex), "a make block with nothing before it says what is missing")


# ── the API ────────────────────────────────────────────────────────────────────────────────────

def t_api():
    c = app.test_client()
    d = c.get("/api/workflows").get_json()
    check(d["templates"][0]["id"] == "daily-video" and d["channels"][0]["id"] == CID and "Polish" in d["languages"],
          "the list carries the blocks, the templates, the channels and the languages")
    w = c.post("/api/workflows", json={"template": "daily-video", "name": "Daily NK"}).get_json()["workflow"]
    check(w["name"] == "Daily NK" and w["schedule"] == "Every day at 08:00" and w["next"], "a workflow from the template")
    r = c.put(f"/api/workflows/{w['id']}", json={"edges": [{"from": "n2", "to": "n1"}]})
    check(r.status_code == 400 and "dot" in r.get_json()["error"], "a bad save answers 400 with the reason")
    r = c.put(f"/api/workflows/{w['id']}", json={"enabled": False}).get_json()
    check(r["workflow"]["enabled"] is False and r["workflow"]["next"] == "", "it can be switched off")
    W.register_node("test.ok", {"label": "OK", "group": "Test", "inputs": 0}, lambda cfg, inp, ctx: {"note": "fine"})
    w2 = c.post("/api/workflows", json={"name": "Tiny"}).get_json()["workflow"]
    c.put(f"/api/workflows/{w2['id']}", json={"nodes": [{"id": "n1", "type": "test.ok", "x": 10, "y": 10}]})
    run = c.post(f"/api/workflows/{w2['id']}/run").get_json()["run"]
    done = wait_run(run["id"])
    got = c.get(f"/api/workflows/{w2['id']}").get_json()
    check(done["state"] == "done" and got["runs"][0]["id"] == run["id"] and got["workflow"]["last_run"]["state"] == "done",
          "Run now runs it and the history shows it")
    check(c.get("/api/workflows/runs/nope").status_code == 404 and c.get("/api/workflows/wf-00000000").status_code == 404,
          "unknown ids answer 404")
    check(c.delete(f"/api/workflows/{w2['id']}").get_json()["ok"] and W.load(w2["id"]) is None, "a workflow can be deleted")


if __name__ == "__main__":
    try:
        t_graph()
        t_schedule()
        t_runner()
        t_blocks()
        t_api()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"ok — {len(OK)} checks passed")
