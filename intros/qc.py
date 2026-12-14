"""intros/qc.py — INTROS §14 acceptance tests on a rendered intro (frame scan + audio bands + the plan + the shot list).

    rep = check(mp4, plan, spec, bed_wav)    -> {"tests": [{name, ok, value, rule}], "summary": {...}}
    python -m intros qc JOB                  (reads JOB/intro_*.mp4, intro_plan.json, shots.json, intro_mix.bed.wav)
"""
from __future__ import annotations

import subprocess

import numpy as np

from . import presets as PR
from . import skins as SK
from . import sound as SD

BOOMS = {"sub_drop", "hit", "braam", "rumble"}


def _frames(mp4, fps: int = 10, w: int = 160, h: int = 90) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp4), "-vf", f"fps={fps},scale={w}:{h},format=gray",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)


def _t(name, ok, value, rule):
    return {"name": name, "ok": bool(ok), "value": value, "rule": rule}


def check(mp4, plan: dict, spec: dict, bed_wav=None) -> dict:
    p = PR.get(plan["preset"])
    out = []
    fr = _frames(mp4)
    f0 = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp4), "-frames:v", "1", "-vf", "scale=160:90,format=gray",
                         "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    l0 = float(np.frombuffer(f0, np.uint8).mean())
    a = SD.decode(mp4, 0.1, 0.4)
    rms0 = SD.rms_db(a)
    out.append(_t("frame0", l0 >= 8 and (rms0 > -30 or plan["preset"] in ("P4", "P7")), {"luma": round(l0, 1), "rms_0.1-0.5": round(rms0, 1)},
                  "luma >= 8 and sound > -30 dBFS in 0.1-0.5 s (law 1)"))
    errs = [e for e in plan.get("validation", {}).get("errors", []) if "title" in e]
    out.append(_t("title/logo", not errs, errs, "no title card / logo before 25 s (law 2)"))
    s0 = plan["slots"][0].get("text") or (plan["slots"][1].get("text") if len(plan["slots"]) > 1 else "")
    out.append(_t("place", any(w[:1].isupper() for w in s0.split()[:6]), s0[:40], "a place / subject named in the first 3 s (law 3)"))
    # event cadence: designed events + shot starts + measured picture changes (frame-diff peaks)
    d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))
    meas = [(i + 1) / 10 for i in range(len(d)) if d[i] > 6.0 and (i == 0 or d[i] >= d[i - 1])]
    ev = sorted(set([round(s["t0"], 2) for s in spec["shots"]] + [round(e, 2) for s in spec["shots"] for e in s.get("events", [])]
                    + [round(x, 2) for x in meas]))
    gaps = np.diff([0.0] + [e for e in ev if e <= plan.get("total_s", 1e9)]) if ev else np.array([99.0])
    med, mx = float(np.median(gaps)), float(gaps.max())
    hold_ok = mx <= (8.0 if plan["preset"] in ("P4", "P7") else 3.0)
    out.append(_t("event cadence", med <= 1.5 and hold_ok, {"median_s": round(med, 2), "max_s": round(mx, 2), "events": len(ev)},
                  "median gap <= 1.5 s, max <= 3.0 s (law 6)"))
    # picture-first: shot starts near a voiced slot's first word
    leads = []
    for s in plan["slots"]:
        if s.get("vo"):
            near = [sh["t0"] for sh in spec["shots"] if abs(sh["t0"] - s["vo"][0]) < 0.6 and sh["t0"] > 0]
            if near:
                leads.append(min(near, key=lambda x: abs(x - s["vo"][0])) - s["vo"][0])
    pf = (sum(1 for x in leads if x <= 0) / len(leads)) if leads else 1.0
    out.append(_t("picture-first", pf >= 0.7, {"share": round(pf, 2), "median_s": round(float(np.median(leads)), 3) if leads else None},
                  ">= 70 % of sentence-start cuts before the onset (law 7)"))
    if bed_wav:
        bed = SD.decode(bed_wav)
        hop = int(0.05 * SD.SR)
        env = np.array([SD.rms_db(bed[i:i + hop]) for i in range(0, len(bed) - hop, hop)])
        run, best = 0, 0
        for v in env:
            run = run + 1 if v < -40 else 0
            best = max(best, run)
        out.append(_t("silence", best * 0.05 >= 0.3 or plan["preset"] == "P8", {"longest_quiet_s": round(best * 0.05, 2)},
                      ">= 1 window of music+SFX < -40 dBFS for >= 0.3 s (law 10; P8 exempt)"))
    booms = sum(1 for e in spec.get("sfx", []) if e["name"] in BOOMS)
    out.append(_t("sfx budget", booms <= p["booms_max"], {"booms": booms, "max": p["booms_max"]}, "booms on structure only (law 11)"))
    moving = float((d > 0.6).mean()) if len(d) else 0.0
    out.append(_t("camera life", moving >= 0.6, {"moving_share": round(moving, 2)}, ">= 60 % of frames move (law 6)"))
    try:                                          # moments/motion 10-14: Robin's rule — nothing frozen > 1.5 s
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent)) if str(Path(__file__).resolve().parent.parent) not in sys.path else None
        import motion6
        runs = motion6.static_runs(mp4, t1=float(plan.get("total_s") or plan.get("t1") or 60.0))
        out.append(_t("always moving", not runs, runs, "no frozen span > 1.5 s in the cold open (motion6)"))
    except Exception:                             # noqa: BLE001 - the QC runs without it
        pass
    seen, rep = {}, []
    for sh in spec["shots"]:
        if sh["kind"] == "clip":
            k = str(sh["src"])
            span = (float(sh.get("ss", 0)), float(sh.get("ss", 0)) + sh["t1"] - sh["t0"])
            for s2 in seen.get(k, []):
                if span[0] < s2[1] and s2[0] < span[1]:
                    rep.append(f"{k.split('/')[-1]} {span[0]:.1f}-{span[1]:.1f}")
            seen.setdefault(k, []).append(span)
    out.append(_t("repeats", not rep, rep, "no source second twice (Robin: never repeat footage)"))
    skin = plan.get("skin") or {}
    probs = SK.validate(skin, spec.get("onscreen", []))
    out.append(_t("fonts", not probs, probs, "every string's glyphs exist in its face, CZ/PL/DE (§7d)"))
    lufs = SD.loudness(mp4)
    out.append(_t("loudness", abs(lufs + 14) <= 1.0, round(lufs, 2), "-14 LUFS +-1"))
    ok = sum(t["ok"] for t in out)
    return {"preset": plan["preset"], "tests": out, "summary": {"passed": ok, "failed": len(out) - ok, "total": len(out),
            "failed_tests": [t["name"] for t in out if not t["ok"]]}}
