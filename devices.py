"""devices — autostyle v2 footage devices: the footage identity of a title (frame, grade, push, finish), treatments as
quality rescue and motivated punctuation, cut-centred transitions between real shots, and the whole-video finish.

Owned by the fx workstream (autostyle v2, 2026-10-03). Ids and their registry entries: lookreg/fx.py. Stdlib only at
import time (numpy is imported lazily for the shot measurements): it is imported inside renders on the Mac, on Windows
and on the Linux farm pods (ffmpeg 5.1 — every fragment passes lookreg.common.check_vf).

How make_video.py calls it (Phase 0 hooks, build/phase0/HOOKS.md). make_video consults devices ONLY when the style's
look has a truthy "fx" key, and any exception here falls back to today's behaviour (logged once as "autostyle v2: ..."),
so a bug in this file never breaks a render:

  prepare(mv, plan, job, style) -> {idx: fx}
      _render_astro_segments, on the FINAL plan, before the render loop. Measures the real shots once (detail = how much
      picture survives above 360p, where the detail sits, bright points, one strong hue; cached in job/fx_detail.json),
      reads the words, chapters and labels, and decides per REAL footage slot: frame + grade (per act) + push + the
      per-segment finish parts, the treatments (by RULES, max/min, gaps) and the transition halves. Writes
      job/fx_plan.json {"<idx>": fx} and job/fx_marks.json {"<idx>": [[offset_s, sound, dB], ...]} (offset from the
      slot's start; names from lookreg.common.SOUNDS). Returns only the slots it styled.
  push(fx, default) -> str      the camera move (perspective, smoothstep) incl. the geometric part of a transition
  grade(fx) -> str              the slot's grade fragment ("" = the channel grade)
  vf(fx, dur) -> str            halation, treatment, transition halves, frame — after the grade, exact slot length
  finish(job_style, filters, last, no_dust_ranges) -> (filters, last)
      _final_mux: film grain (grainmerge, footage windows only) and the finish vignette. Nothing that moves the frame
      (the stall detector watches the finished picture): weave and halation live in the segments instead.
  cinema_skip(job) -> set       plan indices cinema._treat must leave alone (styled slots, except archive dust)
  fx_for(job, idx) -> dict|None one slot's fx from job/fx_plan.json

FRONTIER_FAST_SEGKEY (10-23, default on; =0 as before): a shot's own random parts — its drift / whip direction "dir",
its handheld phase "seed" and its side of an "alternate" push — stay with the SHOT when the plan is renumbered (a slot
put in or taken out earlier: a self-review refill, a dropped sliver). prepare() keeps them in job/fx_keys.json
({"push": look push, "slots": {"<idx>": [name, start, dur]}}) and a slot showing the same clip at the same time for the
same length gets the values it had; a new slot gets today's dir / seed (_seed(name, plan index)) and the push side
opposite the styled slot before it. Before it they followed the plan index, so every styled segment after an early
insert got a new stamp and was rendered again (Concorde 10-22: 217 of 224 re-encoded for 6 changed slots). The first
render of a plan is exactly today's. The trade-off: kept shots keep their sides, so a run of new shots between two kept
ones may end on its kept neighbour's side (two pushes the same way in a row, once at most per run) where a fresh render
of the repaired plan alternates throughout.

fx_plan.json slot keys others read: "frame" (textfx: SAFE_AREA of the slot), "callout" {text, sub, kind, at, dur,
label_t} on a freeze_punch slot (textfx.ass draws it on the held frame), "dust_ok" (cinema may still dust that archive
shot), "t" + "tp" (treatment id + its parameters, tp.at = the beat in the slot), "in" / "out" ([transition, seconds]).
fx_marks.json: {"<plan idx>": [[offset_s from the slot's start, sound, dB]]} — read by sfx.cues (sound WS).

look.fx (written by lookreg.fx.adapt; every key optional):
  {"frame": FRAMES id, "grade": GRADES id, "grade_acts": [GRADES id per act — act 0 = before chapter 1],
   "push": PUSHES id, "push_amount": 0.035,
   "treatments": [{"id": TREATMENTS id, "rule": RULES id, "max": n, "min": n, "min_gap_s": s}],
   "transitions": [{"id": TRANSITIONS id, "at": TRANSITION_AT id, "max": n, "min_gap_s": s}],
   "finish": {"grain": "none|fine|35mm", "grain_amount": 0..1, "halation": 0..0.6, "vignette": "none|soft|heavy",
              "weave": bool}  (or a list of FINISHES ids),
   "palette": {"bg", "ink", "accent", ...}, "inks": {"dark": "#hex", "light": "#hex"}, "smooth": false}

    python3 devices.py check            every fragment through lookreg.common.check_vf
    python3 devices.py demo [out_dir]   contact sheets of every frame/grade/treatment/transition/finish
"""
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

VERSION = "1.1"                # in every fx (segment stamps): 1.1 = the 10-03 fix round (cheaper gate / halation /
                               # grades, retired ids) — v2 segments rendered with 1.0 render again once
W, H, FPS = 1920, 1080, 30
HERE = Path(__file__).resolve().parent
_MV = None                     # the engine module of the last prepare() (finish() reads STYLE_INFO through it)

def _cb(**k) -> str:
    """colorbalance as a per-channel lutrgb (a 256-entry table per channel: ~0.3 ms instead of ~21 ms per 1080p frame).
    vf_colorbalance.c (n5.1 = 8.1) weighs shadows / mids / highlights by the pixel's lightness l = max+min of its
    three channels; the table uses the channel's own value (l = 2v: exact on greys). Used only where that was measured
    invisible — mean dE2000 0.50-0.77, p95 <= 2.9 on the 12 reference frames (clean709, bleach_bypass,
    kodachrome_warm, cold_steel; build/fx LOG F3); the strongly split grades keep the real colorbalance."""
    def ex(s, m, h):
        v, l = "(val/255)", "(2*val/255)"
        ws = f"clip((0.333-{l})*4+0.5,0,1)*0.7"
        wm = f"clip(({l}-0.333)*4+0.5,0,1)*clip((1-{l}-0.333)*4+0.5,0,1)*0.7"
        wh = f"clip(({l}+0.333-1)*4+0.5,0,1)*0.7"
        return f"255*clip({v}+({s})*{ws}+({m})*{wm}+({h})*{wh},0,1)"
    return "lutrgb=" + ":".join(f"{c}='{ex(*(k.get(c + z, 0.0) for z in 'smh'))}'" for c in "rgb")


# ── GRADES: film-stock families (each >= 8 mean dE2000 from every other after a 4 Mb/s encode; build/fx LOG) ───────
GRADES = {
    "natural": "",              # the channel's own look.footage_grade, unchanged
    # 10-03 fix round: gamma 1.21 -> 1.12 + a highlight shoulder (bright skin no longer goes white, archive no longer
    # milky — reviewer), the distance to natural kept by more colour and cooler highlights (natural 8.7, others >= 11)
    "clean709": ("eq=contrast=1.03:saturation=1.34:gamma=1.12,curves=all='0/0.012 0.5/0.57 0.85/0.9 1/0.97',"
                 + _cb(rs=-0.01, bs=0.015, rm=-0.015, bm=0.025, rh=-0.035, bh=0.045)),
    "bleach_bypass": ("eq=saturation=0.55:contrast=1.28:gamma=0.97,"
                      + _cb(rs=-0.01, gs=0.02, bs=-0.01, rm=-0.02, gm=0.025, bm=-0.005, rh=0.01, gh=0.01, bh=-0.01)
                      + ",curves=all='0/0 0.12/0.08 0.5/0.47 0.85/0.94 1/1'"),
    "kodachrome_warm": (_cb(rs=0.05, bs=-0.06, rm=0.07, gm=0.01, bm=-0.09, rh=0.04, bh=-0.08)
                        + ",curves=r='0/0 0.5/0.55 1/1':b='0/0.02 0.5/0.45 1/0.95',"
                          "eq=saturation=1.28:contrast=1.12:gamma=0.97"),
    "cold_steel": (_cb(rs=-0.12, gs=0.0, bs=0.19, rm=-0.11, gm=0.0, bm=0.13, rh=-0.05, bh=0.07)
                   + ",curves=all='0/0.035 0.5/0.49 1/0.97',eq=saturation=0.62:contrast=1.09:gamma=0.97"),
    "tungsten_night": ("colorbalance=rs=-0.16:gs=0.07:bs=0.08:rm=0.02:gm=0.01:bm=-0.05:rh=0.12:gh=0.03:bh=-0.14,"
                       "curves=all='0/0 0.25/0.17 0.75/0.75 1/0.97',eq=saturation=1.04:contrast=1.10:gamma=0.83"),
    "teal_steel": ("colorbalance=rs=-0.18:gs=0.02:bs=0.17:rm=0.09:gm=-0.01:bm=-0.09:rh=0.08:gh=0.01:bh=-0.07,"
                   "eq=saturation=1.06:contrast=1.14:gamma=0.92"),
    "golden_hour": ("colorbalance=rs=0.05:bs=-0.07:rm=0.10:gm=0.03:bm=-0.13:rh=0.07:gh=0.02:bh=-0.09,"
                    "curves=all='0/0.025 1/0.985',eq=saturation=1.14:contrast=0.97:brightness=0.02:gamma=1.05"),
    "mono_silver": "hue=s=0,curves=all='0/0.035 0.25/0.24 0.5/0.55 0.8/0.86 1/0.98',eq=contrast=1.04:gamma=1.04",
    "archive_sepia": "hue=s=0,colorchannelmixer=rr=1.0:gg=0.86:bb=0.66,curves=all='0/0.04 1/0.96',eq=contrast=1.05",
}

# ── FRAMES: how every real shot of the title sits in the 16:9 picture; SAFE_AREA = the picture text may use ─────────
SAFE_AREA = {
    "full": (0, 0, 1920, 1080),
    "scope_239": (0, 138, 1920, 942),
    "scope_200": (0, 60, 1920, 1020),
    "pillar_43_on_blurred_self": (240, 0, 1680, 1080),
    "inset_keyline": (110, 62, 1810, 1018),
    "film_gate": (64, 36, 1856, 1044),
}
FRAMES = tuple(SAFE_AREA)
# retired after the 10-03 review (lookreg/fx.py RETIRED says why): snap_on_beats (push), print_1bit, framed_print,
# blurfill_inset, bleach, anamorphic_streak, spot_colour (treatments), film_burn, shutter_flash, luma_wipe
# (transitions). A look that still names one gets the default instead (_config drops unknown ids).
PUSHES = ("none", "slow_in", "slow_out", "drift_lateral", "handheld_micro", "alternate")

# ── TREATMENTS: rescue = only on shots measured < 720p or archive kinds; punct = motivated punctuation ─────────────
TREATMENTS = {
    "duotone_era":         {"cls": "rescue", "min_dur": 1.4},
    "halftone":            {"cls": "rescue", "min_dur": 1.4},
    "film_gate_weave":     {"cls": "rescue", "min_dur": 1.4},
    "vhs_tape":            {"cls": "rescue", "min_dur": 1.4, "max_eff": 600, "kinds": ("archive", "news", "event", "")},
    "halation_hot":        {"cls": "punct", "min_dur": 1.6, "needs": "highlights"},
    "tiltshift_miniature": {"cls": "punct", "min_dur": 2.4, "min_eff": 720, "kinds": ("aerial",)},
    "speed_ramp":          {"cls": "punct", "min_dur": 2.8, "sound": ("whoosh_out", -22)},
    "freeze_punch":        {"cls": "punct", "min_dur": 2.6, "sound": ("shutter", -14)},
    "punch_detail":        {"cls": "punct", "min_dur": 2.2, "min_eff": 900, "sound": ("whip", -20)},
}
GRAPHIC_T = ("halftone",)                                      # no halation / weave on these
RULES = ("any", "archive", "low_res", "aerial", "person_named", "place_named", "number", "reveal", "chapter_turn",
         "time_jump", "hook")

# ── TRANSITIONS: cut-centred additive halves (out on the tail of slot i, in on the head of slot i+1) ────────────────
# at = where the sound's onset belongs: "out" = it leads into the cut (marked on slot i), "in" = it hits on the cut
TRANSITIONS = {
    "flash_white":   {"out": 0.10, "in": 0.30, "sound": "flash", "db": -16, "at": "in"},
    "dip_black":     {"out": 0.37, "in": 0.40, "sound": "sub_drop", "db": -22, "at": "in"},
    "whip_blur":     {"out": 0.20, "in": 0.20, "sound": "whip", "db": -15, "at": "out"},
    "zoom_through":  {"out": 0.23, "in": 0.23, "sound": "whoosh", "db": -16, "at": "out"},
    "leak_burst":    {"out": 0.47, "in": 0.57, "sound": "riser", "db": -24, "at": "out"},
    "glitch_slice":  {"out": 0.14, "in": 0.10, "sound": "glitch", "db": -16, "at": "out"},
    "crt_off":       {"out": 0.40, "in": 0.30, "sound": "static", "db": -20, "at": "out"},
}
TRANSITION_AT = ("chapter", "time_jump", "reveal", "hook_end", "sparse_any")
# the registry's finishes; "grain_fine" / "grain_35mm" are still understood in a hand-written look.fx.finish list
FINISHES = ("clean", "halation_soft", "vignette_soft", "vignette_heavy", "gate_weave_light")

_DEF_INKS = {"dark": "#161B22", "light": "#ECE3D0"}
_INKS_BY_GRADE = {"cold_steel": ("#101A26", "#DCE6EE"), "teal_steel": ("#0F1E24", "#E9E0CF"),
                  "tungsten_night": ("#141313", "#F0D9B5"), "kodachrome_warm": ("#2A1610", "#F4E2C4"),
                  "golden_hour": ("#2B1C10", "#F6E7C8"), "archive_sepia": ("#24180F", "#EEDFC4"),
                  "bleach_bypass": ("#141617", "#E4E2DC"), "mono_silver": ("#111111", "#EDEDEA")}


# ═════════════════════════════════════════ small helpers ═════════════════════════════════════════════════════════
def _f(x, nd=4) -> str:
    """A number for an ffmpeg expression (no exponent, trimmed)."""
    s = f"{float(x):.{nd}f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def _rgb(hex_, default="#808080") -> tuple:
    h = str(hex_ or default).strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        h = default.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hx(rgb) -> str:
    return "0x%02X%02X%02X" % tuple(max(0, min(255, int(round(c)))) for c in rgb)


def _ss(x: str) -> str:
    """smoothstep of an expression already clipped to 0..1."""
    return f"(({x})*({x})*(3-2*({x})))"


def _frames(dur: float) -> int:
    return max(2, int(round(float(dur) * FPS)))


def _read_json(p: Path, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default


def _write_json(p: Path, data) -> None:
    p = Path(p)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(p)


def _seed(*parts) -> int:
    """A small deterministic number from strings (no hash(): it is salted per process)."""
    h = 2166136261
    for ch in "|".join(str(p) for p in parts):
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return h


# ═════════════════════════════════════════ configuration ═════════════════════════════════════════════════════════
def _style_info(mv, style: str) -> dict:
    return ((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}) if mv is not None and style else {}


def _engine_for(style: str):
    """The engine module that knows `style` (prepare's, else any loaded module with that STYLE_INFO entry)."""
    if _MV is not None and style in (getattr(_MV, "STYLE_INFO", {}) or {}):
        return _MV
    for name in ("make_video", "__main__"):
        m = sys.modules.get(name)
        if m is not None and style in (getattr(m, "STYLE_INFO", {}) or {}):
            return m
    return _MV


def _finish_cfg(raw) -> dict:
    """look.fx.finish (a dict or a list of FINISHES ids) -> {grain, grain_amount, halation, vignette, weave}."""
    out = {"grain": "none", "grain_amount": 0.0, "halation": 0.0, "vignette": "none", "weave": False}
    if isinstance(raw, str):
        raw = [raw]
    if isinstance(raw, (list, tuple)):
        for i in raw:
            i = str(i)
            if i == "grain_fine":
                out.update(grain="fine", grain_amount=0.35)
            elif i == "grain_35mm":
                out.update(grain="35mm", grain_amount=0.35)
            elif i == "halation_soft":
                out["halation"] = 0.3
            elif i in ("vignette_soft", "vignette_heavy"):
                out["vignette"] = i.split("_")[1]
            elif i == "gate_weave_light":
                out["weave"] = True
        return out
    if isinstance(raw, dict):
        g = str(raw.get("grain") or "none").lower()
        out["grain"] = g if g in ("fine", "35mm") else "none"
        amt = raw.get("grain_amount")
        out["grain_amount"] = max(0.0, min(1.0, float(amt))) if amt is not None else 0.35
        out["halation"] = max(0.0, min(0.6, float(raw.get("halation") or 0.0)))
        v = str(raw.get("vignette") or "none").lower()
        out["vignette"] = v if v in ("soft", "heavy") else "none"
        out["weave"] = bool(raw.get("weave"))
    if out["grain"] == "none":
        out["grain_amount"] = 0.0
    return out


def _palette(look: dict, raw: dict) -> dict:
    for src in (raw.get("palette"), (look.get("creative") or {}).get("palette") if isinstance(look.get("creative"), dict)
                else None, (look.get("textfx") or {}).get("palette") if isinstance(look.get("textfx"), dict) else None):
        if isinstance(src, dict) and src:
            return {k: str(v) for k, v in src.items() if isinstance(v, str) and re.fullmatch(r"#?[0-9a-fA-F]{6}", v)}
    return {}


def _config(mv, style: str):
    """The normalised look.fx of a style, None when the style has none."""
    info = _style_info(mv, style)
    look = info.get("look") or {}
    raw = look.get("fx")
    if not raw:
        return None
    raw = raw if isinstance(raw, dict) else {}
    c = {"frame": raw.get("frame") if raw.get("frame") in SAFE_AREA else "full",
         "grade": raw.get("grade") if raw.get("grade") in GRADES else "natural",
         "grade_acts": [g for g in (raw.get("grade_acts") or []) if g in GRADES],
         "push": raw.get("push") if raw.get("push") in PUSHES else "slow_in",
         "push_amount": max(0.0, min(0.12, float(raw.get("push_amount") or 0.035))),
         "finish": _finish_cfg(raw.get("finish")),
         "smooth": bool(raw.get("smooth")),
         "palette": _palette(look, raw)}
    inks = raw.get("inks") if isinstance(raw.get("inks"), dict) else {}
    d0, l0 = _INKS_BY_GRADE.get(c["grade"], (_DEF_INKS["dark"], _DEF_INKS["light"]))
    c["inks"] = {"dark": str(inks.get("dark") or d0), "light": str(inks.get("light") or l0)}
    tr = []
    for t in raw.get("treatments") or []:
        if isinstance(t, dict) and t.get("id") in TREATMENTS:
            tr.append({"id": t["id"], "rule": t.get("rule") if t.get("rule") in RULES else "any",
                       "max": max(0, int(t.get("max") if t.get("max") is not None else 6)),
                       "min": max(0, int(t.get("min") or 0)),
                       "min_gap_s": float(t["min_gap_s"]) if t.get("min_gap_s") is not None else None})
    tx = []
    for t in raw.get("transitions") or []:
        if isinstance(t, dict) and t.get("id") in TRANSITIONS:
            tx.append({"id": t["id"], "at": t.get("at") if t.get("at") in TRANSITION_AT else "sparse_any",
                       "max": max(0, int(t.get("max") if t.get("max") is not None else 4)),
                       "min": max(0, int(t.get("min") or 0)),
                       "min_gap_s": float(t["min_gap_s"]) if t.get("min_gap_s") is not None else None})
    # signature devices "fx:<id>" (SPEC 7.7): their min / max / min_gap_s bind the matching treatment or transition
    for sig in info.get("signature") or []:
        if not isinstance(sig, dict):
            continue
        dev = str(sig.get("device") or "")
        if not dev.startswith("fx:"):
            continue
        sid = dev[3:]
        tgt = next((t for t in tr + tx if t["id"] == sid), None)
        if tgt is None:
            if sid in TREATMENTS:
                tgt = {"id": sid, "rule": "any", "max": 3, "min": 0, "min_gap_s": None}
                tr.append(tgt)
            elif sid in TRANSITIONS:
                tgt = {"id": sid, "at": "sparse_any", "max": 3, "min": 0, "min_gap_s": None}
                tx.append(tgt)
            else:
                continue
        if sig.get("max") is not None:
            tgt["max"] = max(0, int(sig["max"]))
        if sig.get("min") is not None:
            tgt["min"] = max(0, min(int(sig["min"]), tgt["max"]))
        if sig.get("min_gap_s") is not None:
            tgt["min_gap_s"] = float(sig["min_gap_s"])
    c["treatments"], c["transitions"] = tr, tx
    pac = info.get("pacing") or {}
    try:
        c["hook_s"] = float(pac.get("hook_s") or 40.0)
    except (TypeError, ValueError):
        c["hook_s"] = 40.0
    c["cinema"] = look.get("cinema") if isinstance(look.get("cinema"), dict) else {}
    return c


# ═════════════════════════════════════════ shot measurements ═════════════════════════════════════════════════════
def _probe_dur(p: Path) -> float:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                           capture_output=True, text=True, timeout=30)
        return float(r.stdout.strip() or 0)
    except (subprocess.SubprocessError, OSError, ValueError):
        return 0.0


def eff_from_detail(s: float) -> int:
    """Effective picture height from the detail score (calibrated 10-03 on synthetic 360/480/720p versions of sharp
    1080p shots and by eye on 40 NK-DE / Apollo clips; build/fx/LOG.md step 1)."""
    for lim, h in ((1.0, 360), (2.0, 480), (3.5, 576), (5.0, 720), (8.0, 900)):
        if s < lim:
            return h
    return 1080


def _pillar_x(prof: list, skin) -> int:
    """Left edge (0..480 px) of the 1440-wide 4:3 window that keeps the most of the shot: detail energy per column
    (prof: rows of 43 40-px blocks from x=96) and, where the shot shows skin, mostly the skin columns (a face cut at
    the edge is the failure); a light pull to the centre when it is balanced."""
    import numpy as np
    e = np.zeros(W)
    if prof:
        d = np.mean(np.asarray(prof, dtype=np.float64), axis=0)
        for j, v in enumerate(d):
            e[96 + 40 * j:96 + 40 * (j + 1)] += v
        if e.sum() > 0:
            e /= e.sum()
    if skin is not None:
        s = np.repeat(np.asarray(skin, dtype=np.float64), W // len(skin))[:W]
        if s.mean() > 0.01:                                   # >= 1 % of the frame is skin: faces lead
            e = 0.35 * e + 0.65 * s / s.sum()
    if e.sum() <= 0:
        return 240
    d = np.arange(1440)
    wt = 0.5 + 0.5 * np.clip(np.minimum(d, 1439 - d) / 120.0, 0, 1)     # content hard on the window edge counts half
    best, bx = -1.0, 240
    for x in range(0, 481, 8):
        sc = float((e[x:x + 1440] * wt).sum()) - 0.04 * abs(x - 240) / 240.0
        if sc > best:
            best, bx = sc, x
    return int(bx)


def _measure(path: Path, colour: bool, pillar: bool = False) -> dict:
    """Detail score S (mean of the top-20 % 40x40 blocks of |frame - frame via 640x360|), where the detail sits
    (cx, cy), the share of bright points, (colour) the strongest saturated hue and (pillar) the 4:3 window "px" —
    the centre when the source already has side bars. Two frames, at 30 % and 70 %."""
    import numpy as np
    d = _probe_dur(path) or 3.0
    S, cx, cy, hi, prof, bars = [], [], [], [], [], []
    fc = ("format=gray,scale=1920:1080,split=2[o][c];[c]scale=640:360:flags=area,"
          "scale=1920:1080:flags=bicubic[c2];[o][c2]vstack=inputs=2")
    for f in (0.3, 0.7):
        try:
            p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{d * f:.2f}", "-i", str(path), "-frames:v", "1",
                                "-filter_complex", f"[0:v]{fc}", "-f", "rawvideo", "-pix_fmt", "gray", "-threads", "1",
                                "-"], capture_output=True, timeout=90)
        except (subprocess.SubprocessError, OSError):
            continue
        a = np.frombuffer(p.stdout, np.uint8)
        if a.size != W * H * 2:
            continue
        a = a.reshape(2, H, W).astype(np.float32)
        if pillar:                                            # a 4:3 source in a 16:9 file: dark flat side bands
            col = a[0].mean(axis=0)
            bars.append(bool(col[:200].mean() < 26 and col[-200:].mean() < 26 and col[480:1440].mean() > 34
                             and a[0][:, :200].std() < 6 and a[0][:, -200:].std() < 6))
        a = a[:, 60:-60, 96:-96]
        diff = np.abs(a[0] - a[1])
        b = 40
        hh, ww = diff.shape[0] // b * b, diff.shape[1] // b * b
        bl = diff[:hh, :ww].reshape(hh // b, b, ww // b, b).mean(axis=(1, 3))
        flat = np.sort(bl.ravel())
        S.append(float(flat[-max(1, flat.size // 5):].mean()))
        top = bl >= np.percentile(bl, 90)
        ys, xs = np.nonzero(top)
        wts = bl[top]
        if wts.sum() > 0:
            cx.append(float(((xs + 0.5) * b * wts).sum() / wts.sum() + 96) / W)
            cy.append(float(((ys + 0.5) * b * wts).sum() / wts.sum() + 60) / H)
        hi.append(float((a[0] > 228).mean()))
        if pillar:
            prof.append(bl.sum(axis=0))
    out = {"s": round(float(np.mean(S)), 3) if S else None,
           "cx": round(min(0.68, max(0.32, float(np.mean(cx)))), 3) if cx else 0.5,
           "cy": round(min(0.62, max(0.30, float(np.mean(cy)))), 3) if cy else 0.45,
           "hi": round(float(np.mean(hi)), 4) if hi else 0.0, "hue": None}
    skin = None
    hues, skins = [], []
    for f in ((0.25, 0.5, 0.75) if colour else (0.5,)) if (colour or pillar) else ():
        try:
            p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{d * f:.2f}", "-i", str(path), "-frames:v", "1",
                                "-vf", "scale=160:90:flags=area,format=rgb24", "-f", "rawvideo", "-threads", "1", "-"],
                               capture_output=True, timeout=60)
        except (subprocess.SubprocessError, OSError):
            continue
        a = np.frombuffer(p.stdout, np.uint8)
        if a.size != 160 * 90 * 3:
            continue
        px = a.reshape(-1, 3).astype(np.float32) / 255.0
        r, g, b_ = px[:, 0] * 255, px[:, 1] * 255, px[:, 2] * 255
        y = 0.299 * r + 0.587 * g + 0.114 * b_
        cb, cr = 128 + 0.564 * (b_ - y), 128 + 0.713 * (r - y)
        sk = (y > 50) & (cb > 77) & (cb < 127) & (cr > 136) & (cr < 173)
        skins.append(float(sk.mean()))
        if colour:
            hues.append(_strong_hue(px))
        if pillar and f == 0.5:
            skin = sk.reshape(90, 160).mean(axis=0)
    if colour and hues:
        # a colour key on video only looks deliberate on a shot without faces (skin near the key colour holds in
        # blotches — review 10-03, NK-DE slot 361) and with the colour there through the shot (2 of 3 frames)
        got = [_rgb(h) for h in hues if h]
        same = [c for c in got if sum(1 for o in got if sum(abs(c[j] - o[j]) for j in range(3)) < 90) >= 2]
        if max(skins or [1.0]) < 0.006 and len(same) >= 2:
            out["hue"] = "#%02X%02X%02X" % tuple(int(sum(c[j] for c in same) / len(same)) for j in range(3))
        out["skin"] = round(max(skins), 4) if skins else None
    if pillar:
        out["px"] = 240 if (bars and sum(bars) * 2 >= len(bars)) else _pillar_x(prof, skin)
    return out


def _strong_hue(px):
    """#hex of the one strong colour of the shot (a flag, fire, a uniform): bright, saturated, 3-30 % of the frame and
    most of all the strong pixels, else None. The whole skin / brown / wood band (12-50 degrees) does not count unless
    it is fire-bright (review 10-03: a brown-red hue kept skin, a door and a logo in colour; wood did nothing)."""
    import numpy as np
    mx, mn = px.max(axis=1), px.min(axis=1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    r, g, b = px[:, 0], px[:, 1], px[:, 2]
    dlt = np.maximum(mx - mn, 1e-6)
    hue = np.where(mx == r, ((g - b) / dlt) % 6, np.where(mx == g, (b - r) / dlt + 2, (r - g) / dlt + 4)) * 60
    ok = (sat > 0.62) & (mx > 0.42) & ((mx - mn) > 0.34)
    # flag / uniform reds sit at 0-12 degrees in video (the NK flag measured 5-10): kept when really saturated; the
    # skin / brown / wood band 12-50 only when fire-bright
    earthy = (hue >= 12) & (hue < 50) & ~((mx > 0.85) & (sat > 0.8))
    dull_red = (hue < 12) & ((sat <= 0.7) | (mx <= 0.6))      # brick / shadowed-skin reds (review: slot 345)
    ok &= ~earthy & ~dull_red
    n = px.shape[0]
    if ok.sum() < 0.03 * n:
        return None
    bins = ((hue[ok] + 15) // 30).astype(int) % 12             # bins centred on 0, 30, ... (reds stay together)
    counts = np.bincount(bins, minlength=12)
    k = int(counts.argmax())
    if not (0.03 * n <= counts[k] <= 0.30 * n) or counts[k] < 0.6 * ok.sum():
        return None
    sel = px[ok][bins == k].mean(axis=0) * 255
    return "#%02X%02X%02X" % tuple(int(v) for v in sel)


def _cadence(path: Path) -> float:
    """Share of frames that repeat the one before (160x90 grey, first 4 s): ~0.17-0.2 = a 24/25 fps source cut at 30
    (judder every 5th / 6th frame), ~0 = native 30, 1.0 = a still. -1 when unreadable."""
    import numpy as np
    try:
        p = subprocess.run(["ffmpeg", "-v", "error", "-t", "4", "-i", str(path), "-vf", "scale=160:90,format=gray",
                            "-f", "rawvideo", "-threads", "1", "-"], capture_output=True, timeout=60)
    except (subprocess.SubprocessError, OSError):
        return -1.0
    a = np.frombuffer(p.stdout, np.uint8)
    if a.size < 160 * 90 * 3:
        return -1.0
    a = a[:a.size // (160 * 90) * 160 * 90].reshape(-1, 90, 160).astype(np.int16)
    d = np.abs(np.diff(a, axis=0)).mean(axis=(1, 2))
    return round(float((d < 0.15).mean()), 3)


_HUE_V = 4                     # _strong_hue rules version (10-03 fix round): older cached hues are measured again


def _details(job: Path, names_paths: dict, colour: bool, cadence: bool = False, pillar: bool = False) -> dict:
    """{clip name: measurement}, cached in job/fx_detail.json by size + mtime."""
    cache_f = job / "fx_detail.json"
    cache = _read_json(cache_f, {})
    cache = cache if isinstance(cache, dict) else {}
    todo = []
    for name, path in names_paths.items():
        try:
            st = Path(path).stat()
            key = f"{st.st_size}:{int(st.st_mtime)}"
        except OSError:
            continue
        c = cache.get(name)
        if not (isinstance(c, dict) and c.get("k") == key
                and (not colour or "hue" in c and c.get("col") and c.get("hv") == _HUE_V)
                and (not cadence or "dup" in c) and (not pillar or "px" in c)):
            todo.append((name, path, key))
    if todo:
        from concurrent.futures import ThreadPoolExecutor

        def one(t):
            name, path, key = t
            try:
                m = _measure(Path(path), colour, pillar)
            except Exception:                                  # noqa: BLE001 - an unreadable clip is just unmeasured
                m = {"s": None, "cx": 0.5, "cy": 0.45, "hi": 0.0, "hue": None}
                if pillar:
                    m["px"] = 240
            m.update(k=key, col=bool(colour))
            if colour:
                m["hv"] = _HUE_V
            if cadence:
                m["dup"] = _cadence(Path(path))
            return name, m
        # one decode thread each; a third of the cores (2..4) — the segment render that follows uses the rest
        with ThreadPoolExecutor(max_workers=max(2, min(4, (os.cpu_count() or 4) // 3))) as ex:
            for name, m in ex.map(one, todo):
                cache[name] = m
        try:
            _write_json(cache_f, cache)
        except OSError:
            pass
    return cache


# ═════════════════════════════════════════ what the job knows ════════════════════════════════════════════════════
def _safe_vid(vid: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(vid))[:110]           # = youtube._safe


def _sec(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return sum(float(x) * 60 ** i for i, x in enumerate(reversed(str(v or "0").split(":"))))
    except ValueError:
        return 0.0


def _clip_rows(job: Path) -> dict:
    """clip file name -> {kind, vid, eff_h} from youtube/clips.json + the shot logs (like cinema._kinds)."""
    ydir = job / "youtube"
    rows = _read_json(ydir / "clips.json", [])
    out, logs = {}, {}
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not r.get("path"):
            continue
        vid = str(r.get("video") or "")
        if vid not in logs:
            logs[vid] = (_read_json(ydir / "catalog" / f"{_safe_vid(vid)}.json", {}) or {}).get("shots") or []
        s, e = float(r.get("start") or 0), float(r.get("end") or 0)
        best, over = "", 0.0
        for sh in logs[vid]:
            ov = min(_sec(sh.get("end")), e) - max(_sec(sh.get("start")), s)
            if ov > over:
                best, over = str(sh.get("kind") or ""), ov
        if vid.startswith("ia:") and not best:
            best = "archive"
        eff = r.get("eff_h")
        try:
            eff = int(eff) if eff else None
        except (TypeError, ValueError):
            eff = None
        out[Path(str(r["path"])).name] = {"kind": best, "vid": vid, "eff_h": eff}
    return out


_YEAR = re.compile(r"^[\"'(\[]*(1[5-9]\d\d|20[0-4]\d)(?:er|s|’s|'s)?[.,;:!?\"')\]]*$")
_SENT_END = re.compile(r"[.!?…][\"'”»)\]]*$")


def _beats(job: Path, cfg: dict, total: float) -> dict:
    """Moments in the voice the rules key on: {words, years, time_jumps, reveals, sentence_gaps, chapters, labels}."""
    heard = _read_json(job / "words_heard.json", [])
    words = []
    for w in heard if isinstance(heard, list) else []:
        try:
            words.append((str(w[0]), float(w[1]), float(w[2])))
        except (TypeError, ValueError, IndexError):
            continue
    words.sort(key=lambda x: x[1])
    chapters = sorted(float(c["t"]) for c in (_read_json(job / "chapters.json", []) or [])
                      if isinstance(c, dict) and c.get("t") is not None)
    labels = [o for o in (_read_json(job / "overlays.json", []) or []) if isinstance(o, dict) and "t" in o]
    jumps, last_year = [], None
    for w, s, _e in words:
        m = _YEAR.match(w)
        if m:
            y = int(m.group(1))
            if last_year is not None and abs(y - last_year) >= 3:
                jumps.append(s)
            last_year = y
    jumps += [float(o["t"]) for o in labels if o.get("style") == "date"]
    gaps, reveals = [], []
    for i in range(1, len(words)):
        if _SENT_END.search(words[i - 1][0]):
            gaps.append((words[i - 1][2], words[i][1]))
            if words[i][1] - words[i - 1][2] >= 0.75 and not any(abs(words[i][1] - c) < 4 for c in chapters):
                reveals.append(words[i][1])
    reveals += [float(o["t"]) for o in labels if o.get("style") == "phrase"]
    hook_end = min([cfg.get("hook_s", 40.0)] + [c for c in chapters if c > 15])
    checks = _read_json(job / "label_check.json", {})
    return {"words": words, "time_jumps": sorted(jumps), "reveals": sorted(reveals), "gaps": gaps,
            "chapters": chapters, "labels": labels, "hook_end": hook_end, "total": total,
            "checks": checks if isinstance(checks, dict) else {}}


def _in(ts, a, b) -> bool:
    return any(a <= t < b for t in ts)


def _label_in(labels, styles, a, b) -> bool:
    for o in labels:
        if o.get("style") in styles:
            t0, t1 = float(o.get("t") or 0), float(o.get("t") or 0) + float(o.get("dur") or 2.0)
            if t0 < b and t1 > a:
                return True
    return False


def _first_word(words, a, b, pred):
    for w, s, _e in words:
        if a <= s < b and pred(w):
            return s
    return None


def _beat_in(beats: dict, a: float, b: float):
    """The motivated moment inside [a, b): a name / number / place / date label the director placed there, else the
    first figure the voice says; None when there is neither (capitalised words are no signal — German nouns)."""
    for o in sorted(beats["labels"], key=lambda o: float(o.get("t") or 0)):
        t0 = float(o.get("t") or 0)
        if o.get("style") in ("name", "number", "place", "date") and a <= t0 < b:
            return t0
    return _first_word(beats["words"], a, b, lambda w: bool(re.search(r"\d", w)))


# ═════════════════════════════════════════ prepare ═══════════════════════════════════════════════════════════════
def _segkey_on() -> bool:
    """FRONTIER_FAST_SEGKEY (default on): a shot keeps its random fx parts when the plan is renumbered."""
    return (os.environ.get("FRONTIER_FAST_SEGKEY") or "1").strip().lower() not in ("0", "false", "no", "off")


def _prev_shots(job: Path) -> tuple:
    """(look push of the last prepare, {clip name: [(start, dur, fx)]}) from the fx_plan.json + fx_keys.json the last
    prepare() of this job wrote; ("", {}) when there is none or they do not belong together."""
    fxp, keys = _read_json(job / "fx_plan.json", None), _read_json(job / "fx_keys.json", None)
    if not isinstance(fxp, dict) or not isinstance(keys, dict) or not isinstance(keys.get("slots"), dict):
        return "", {}
    out: dict = {}
    for k, row in keys["slots"].items():
        f = fxp.get(str(k))
        try:
            name, a, d = str(row[0]), float(row[1]), float(row[2])
        except (TypeError, ValueError, IndexError):
            continue
        if isinstance(f, dict):
            out.setdefault(name, []).append((a, d, f))
    return str(keys.get("push") or ""), out


def _same_shot(prev: dict, s: dict):
    """The fx this clip had at this film time and length in the last prepare (timeline.align's rule: the same
    signature within 0.06 s), else None."""
    for a, d, f in prev.get(s["name"]) or ():
        if abs(a - s["start"]) < 0.06 and abs(d - s["dur"]) < 0.005:
            return f
    return None


def prepare(mv, plan, job, style) -> dict:
    """{plan index: fx} for this job's real footage slots; writes job/fx_plan.json + job/fx_marks.json (+ fx_keys.json:
    which shot each index was, so a renumbered plan keeps each shot's random parts — FRONTIER_FAST_SEGKEY)."""
    global _MV
    _MV = mv
    job = Path(job)
    prev_push, prev = _prev_shots(job) if _segkey_on() else ("", {})
    for stale in ("fx_plan.json", "fx_marks.json", "fx_keys.json"):
        try:
            (job / stale).unlink()
        except OSError:
            pass
    cfg = _config(mv, style)
    if cfg is None:
        return {}
    real = {}
    try:
        real = mv._footage_seconds(job)
    except Exception:                                          # noqa: BLE001
        real = {k: float(v) for k, v in (_read_json(job / "footage_seconds.json", {}) or {}).items()}
    t, starts = 0.0, []
    for e in plan:
        starts.append(t)
        t += float(e[3])
    total = t
    # a slot right before a leaking one is rendered by _render_video_segment (it carries the leak's first half) and
    # never sees fx: it is left out, or it would lose its frame / grade for one shot and get half a transition
    slots = [i for i, e in enumerate(plan) if e[0] == "video" and Path(str(e[1])).name in real and not e[2]
             and not (i + 1 < len(plan) and plan[i + 1][2])]
    if not slots:
        _write_json(job / "fx_plan.json", {})
        _write_json(job / "fx_marks.json", {})
        return {}
    rows = _clip_rows(job)
    beats = _beats(job, cfg, total)
    pillar = cfg["frame"] == "pillar_43_on_blurred_self"       # the 4:3 window is measured per shot
    need_detail = bool(cfg["treatments"]) or cfg["smooth"] or pillar
    colour = False             # no device keys on a hue since spot_colour was retired (the measurement stays, unused)
    names = {Path(str(plan[i][1])).name: str(plan[i][1]) for i in slots}
    det = _details(job, names, colour, cfg["smooth"], pillar) if need_detail else {}
    info = {}
    for n, i in enumerate(slots):
        name = Path(str(plan[i][1])).name
        row = rows.get(name) or {}
        m = det.get(name) or {}
        eff = row.get("eff_h") or (eff_from_detail(m["s"]) if m.get("s") is not None else None)
        a, dur = starts[i], float(plan[i][3])
        act = sum(1 for c in beats["chapters"] if c <= a + 0.5)
        info[i] = {"i": i, "n": n, "start": a, "dur": dur, "end": a + dur, "name": name, "kind": row.get("kind", ""),
                   "vid": row.get("vid", ""), "eff": eff, "cx": m.get("cx", 0.5), "cy": m.get("cy", 0.45),
                   "hi": m.get("hi", 0.0), "hue": m.get("hue"), "act": act, "dup": m.get("dup"),
                   "slowed": dur > float(real.get(name) or dur) * 1.03, "px": m.get("px", 240)}
    fx = {}
    last = None                                          # the push the styled slot before this one got
    for i in slots:
        s = info[i]
        g = cfg["grade_acts"][min(s["act"], len(cfg["grade_acts"]) - 1)] if cfg["grade_acts"] else cfg["grade"]
        p = cfg["push"]
        was = _same_shot(prev, s) if prev else None      # FRONTIER_FAST_SEGKEY: this shot's parts from the last plan
        if p == "alternate":
            p = "slow_in" if s["n"] % 2 == 0 else "slow_out"
            if was is not None and prev_push == "alternate" and was.get("push") in ("slow_in", "slow_out"):
                p = was["push"]
            elif prev and last in ("slow_in", "slow_out"):
                # a shot that is new since the last plan pushes the other way from the shot before it (a kept shot
                # keeps its side, so after a renumbering the ordinal's parity may be the kept neighbour's own). On
                # the first plan this is the ordinal's parity exactly; a run of new shots between two kept ones can
                # still end on its kept neighbour's side when the run's length has the other parity (two sides, both
                # neighbours fixed) — once at most per run, where a fresh render alternates throughout
                p = "slow_out" if last == "slow_in" else "slow_in"
            last = p
        dr, sd = (1 if _seed(s["name"], i) % 2 else -1), _seed(s["name"], i) % 997
        if was is not None:
            dr = was["dir"] if was.get("dir") in (1, -1) else dr
            sd = was["seed"] if isinstance(was.get("seed"), int) and not isinstance(was.get("seed"), bool) else sd
        f = {"v": VERSION, "d": round(s["dur"], 3), "frame": cfg["frame"], "grade": g, "push": p,
             "pz": round(cfg["push_amount"], 4), "dir": dr, "seed": sd}
        fin = cfg["finish"]
        if fin["halation"] > 0 or fin["weave"]:
            f["fin"] = {"hal": round(fin["halation"], 3), "weave": bool(fin["weave"])}
        # look.fx.smooth (opt-in): motion-interpolate shots that judder (a 24/25 fps source cut at 30) or play slowed
        if cfg["smooth"] and ((s["dup"] is not None and 0.08 <= s["dup"] <= 0.6) or s["slowed"]):
            f["smooth"] = True
        if pillar:
            f["px"] = int(max(0, min(480, int(s.get("px", 240)))))
        if cfg["frame"] in ("inset_keyline",):
            f["pal"] = {"rule": cfg["palette"].get("rule") or cfg["palette"].get("ink") or "#8A857C",
                        "ground": cfg["palette"].get("bg") or "#0D0E10"}
        fx[i] = f
    marks: dict = {}
    _assign_treatments(fx, info, slots, cfg, beats, marks)
    _assign_transitions(fx, info, slots, cfg, beats, marks)
    # cinema may still lay its archive dust on an untreated archive shot whose frame leaves the picture whole
    dust = cfg["cinema"].get("dust_on_archive", True) is not False
    for i in slots:
        s = info[i]
        if (dust and not fx[i].get("t") and fx[i]["frame"] in ("full", "scope_239", "scope_200", "film_gate")
                and s["kind"] in ("archive", "still")):
            fx[i]["dust_ok"] = True
    _write_json(job / "fx_plan.json", {str(k): v for k, v in sorted(fx.items())})
    _write_json(job / "fx_marks.json", {str(k): v for k, v in sorted(marks.items())})
    if _segkey_on():
        _write_json(job / "fx_keys.json", {"push": cfg["push"], "slots": {
            str(i): [info[i]["name"], round(info[i]["start"], 3), round(info[i]["dur"], 4)] for i in sorted(fx)}})
    try:
        nt = sum(1 for v in fx.values() if v.get("t"))
        nx = sum(1 for v in fx.values() if v.get("out"))
        mv.log(f"fx: {len(fx)} real shot(s) in the title's look ({cfg['frame']}, {cfg['grade']}, {cfg['push']}) — "
               f"{nt} treated, {nx} transition(s)")
    except Exception:                                          # noqa: BLE001
        pass
    return fx


def _rule_ok(s: dict, rule: str, beats: dict) -> bool:
    a, b = s["start"], s["end"]
    if rule == "any":
        return True
    if rule == "archive":
        return s["kind"] in ("archive", "still") or str(s["vid"]).startswith("ia:")
    if rule == "low_res":
        return s["eff"] is not None and s["eff"] < 720
    if rule == "aerial":
        return s["kind"] == "aerial"
    if rule == "person_named":
        return _label_in(beats["labels"], ("name",), a, b)
    if rule == "place_named":
        return _label_in(beats["labels"], ("place",), a, b)
    if rule == "number":
        return (_label_in(beats["labels"], ("number",), a, b)
                or _first_word(beats["words"], a, b, lambda w: bool(re.search(r"\d", w)) and not _YEAR.match(w))
                is not None)
    if rule == "reveal":
        return _in(beats["reveals"], a - 0.3, b - 0.5)
    if rule == "chapter_turn":
        return any(c - 0.3 <= a < c + 12 for c in beats["chapters"])
    if rule == "time_jump":
        return _in(beats["time_jumps"], a - 0.5, b - 0.5)
    if rule == "hook":
        return a < beats["hook_end"]
    return False


def _eligible(s: dict, tid: str) -> bool:
    meta = TREATMENTS[tid]
    if s["dur"] < meta.get("min_dur", 1.5):
        return False
    archive = s["kind"] in ("archive", "still") or str(s["vid"]).startswith("ia:")
    low = s["eff"] is not None and s["eff"] < 720
    if meta["cls"] == "rescue" and not (archive or low):
        return False                                           # sharp modern 1080p stays clean (SPEC 7.5)
    if meta.get("max_eff") and not (s["eff"] is not None and s["eff"] <= meta["max_eff"]):
        return False
    if meta.get("min_eff") and not (s["eff"] is not None and s["eff"] >= meta["min_eff"]):
        return False
    if meta.get("kinds") and s["kind"] not in meta["kinds"]:
        return False
    if meta.get("needs") == "hue" and not s.get("hue"):
        return False
    if meta.get("needs") == "highlights" and not (0.002 <= float(s.get("hi") or 0) <= 0.12):
        return False
    return True


def _spread_pick(cands: list, k: int, free, take) -> int:
    """Take up to k candidates spread evenly over the time they cover (deterministic): for each of k evenly spaced
    target times the nearest candidate that is still free(). Returns how many were taken."""
    if k <= 0 or not cands:
        return 0
    cands = sorted(cands, key=lambda c: (c["start"], c["i"]))
    a, b = cands[0]["start"], cands[-1]["start"]
    n = 0
    for j in range(k):
        tgt = a + (b - a) * (j + 0.5) / k if k > 1 else (a + b) / 2
        for c in sorted(cands, key=lambda c: (abs(c["start"] - tgt), c["i"])):
            if free(c):
                take(c)
                n += 1
                break
    return n


def _assign_treatments(fx, info, slots, cfg, beats, marks) -> None:
    """Treatments by RULES, in the order the look lists them (one per slot). Rescue treatments go on whole runs of
    consecutive soft/archive shots (a sequence in one treatment reads as an era cue, a lone one as a glitch): a run
    is >= 2 shots (>= 3 when a long passage is cut into pieces), is taken whole or not at all (never trimmed to fill
    the count), keeps min_gap_s from EVERY rescue run (any treatment: two looks back to back read as a glitch too)
    and stays out of the hook unless its rule is "hook". Punctuation goes on single motivated shots, spread over the
    film, min_gap_s apart (25 s by default) and never within 8 s of another punctuation. `min` promotes from the rule
    to any eligible shot."""
    spans: dict = {}                                           # punctuation id -> [(start, end)] of its shots
    rescue_spans: list = []                                    # every rescue run of any id
    punct_times: list = []
    for spec in cfg["treatments"]:
        tid, meta = spec["id"], TREATMENTS[spec["id"]]
        rescue = meta["cls"] == "rescue"
        gap = spec["min_gap_s"] if spec["min_gap_s"] is not None else (12.0 if rescue else 25.0)
        mx, mn = spec["max"], min(spec["min"], spec["max"])
        if mx <= 0:
            continue
        state = {"count": 0}

        def clear_of(a, b):
            pool = rescue_spans if rescue else spans.get(tid, [])
            return not any(a < e + gap and b > s - gap for s, e in pool)

        def free(s):
            if fx[s["i"]].get("t") or not clear_of(s["start"], s["end"]):
                return False
            return rescue or not any(abs(s["start"] - t0) < 8.0 for t0 in punct_times)

        def take(s):
            fx[s["i"]]["t"] = tid
            fx[s["i"]]["tp"] = _treat_params(tid, s, cfg, beats)
            if "callout" in fx[s["i"]]["tp"]:                 # textfx.ass reads it at the fx top level
                fx[s["i"]]["callout"] = fx[s["i"]]["tp"].pop("callout")
            if not rescue:
                spans.setdefault(tid, []).append((s["start"], s["end"]))
                punct_times.append(s["start"])
            snd = meta.get("sound")
            if snd:
                marks.setdefault(s["i"], []).append([round(float(fx[s["i"]]["tp"].get("at", 0.0)), 3), snd[0],
                                                     snd[1]])
            state["count"] += 1

        rules = [spec["rule"]] + (["any"] if mn and spec["rule"] != "any" else [])
        for rule in rules:
            limit = mx if rule == spec["rule"] else mn
            if state["count"] >= limit:
                break
            cands = [info[i] for i in slots if _eligible(info[i], tid) and _rule_ok(info[i], rule, beats)]
            if not rescue:
                _spread_pick(cands, limit - state["count"], free, take)
                continue
            # runs of FREE consecutive shots (a shot an earlier treatment took ends the run), outside the hook
            cands = [s for s in cands if not fx[s["i"]].get("t") and (rule == "hook" or s["start"] >= beats["hook_end"])]
            runs, cur = [], []
            for s in cands:
                if cur and s["i"] == cur[-1]["i"] + 1:
                    cur.append(s)
                else:
                    if cur:
                        runs.append(cur)
                    cur = [s]
            if cur:
                runs.append(cur)
            # a sequence is at most ~8 shots (one look per era passage, not a whole act); a longer passage is cut in
            # even pieces of >= 3 shots (the min gap then leaves the neighbouring piece clean)
            cap = min(8, max(2, mx // 2)) if mx >= 6 else mx
            pieces = []
            for r in runs:
                if len(r) < 2:
                    continue                                   # a lone treated shot reads as a glitch
                if len(r) <= cap:
                    pieces.append(r)
                    continue
                c = max(1, min(-(-len(r) // cap), len(r) // 3))
                size, extra = divmod(len(r), c)
                j = 0
                for q in range(c):
                    k = size + (1 if q < extra else 0)
                    pieces.append(r[j:j + k])
                    j += k
            # the longest, softest first
            pieces.sort(key=lambda r: (-len(r), sum((x["eff"] or 720) for x in r) / len(r), r[0]["start"]))
            for run in pieces:
                if state["count"] >= limit:
                    break
                if state["count"] + len(run) > limit:          # never a part of a run just to fill the count
                    continue
                if any(fx[s["i"]].get("t") for s in run) or not clear_of(run[0]["start"], run[-1]["end"]):
                    continue
                for s in run:
                    take(s)
                rescue_spans.append((run[0]["start"], run[-1]["end"]))


def _label_verified(beats: dict, lab: dict, clip_name: str) -> bool:
    """A number / date label is no identity claim; a name / place label counts only with a "yes" verdict in
    label_check.json for that label over this clip (keys: style|text|sub|at|clip — make_video._label_check)."""
    st = str(lab.get("style") or "")
    if st not in ("name", "place"):
        return True
    head = f"{st}|{lab.get('text')}|{lab.get('sub') or ''}|"
    for k, v in (beats.get("checks") or {}).items():
        if (isinstance(v, dict) and str(k).startswith(head) and str(k).endswith(f"|{clip_name}")
                and str(v.get("fits") or "").lower() == "yes"):
            return True
    return False


def _treat_params(tid: str, s: dict, cfg: dict, beats: dict) -> dict:
    """Everything a treatment needs to draw this slot (all of it goes into the segment's cache stamp)."""
    dur, a = s["dur"], s["start"]
    p: dict = {}
    if tid in ("duotone_era", "halftone"):
        p["dark"], p["light"] = cfg["inks"]["dark"], cfg["inks"]["light"]
    elif tid in ("freeze_punch", "punch_detail", "speed_ramp"):
        # on the named thing / the figure when the voice says it inside the shot, else ~40 % in
        b = _beat_in(beats, a + 0.5, a + dur - 1.2)
        at = (b - a) if b is not None else dur * 0.4
        at = max(0.45, min(dur - (1.6 if tid == "freeze_punch" else 1.1), at))
        p["at"] = round(at, 3)
        p["cx"], p["cy"] = s.get("cx", 0.5), s.get("cy", 0.45)
        if tid == "freeze_punch":
            # the label the freeze lands on becomes textfx's callout for the held frame (textfx.ass reads
            # fx_plan.json); no pointer position: the shot's detail point is not necessarily the named person.
            # A frozen frame + a name says "this is him": a name / place label only when the label check
            # (make_video._label_check, label_check.json) said this picture fits it (review 10-03)
            lab = next((o for o in sorted(beats["labels"], key=lambda o: float(o.get("t") or 0))
                        if o.get("style") in ("name", "number", "place", "date")
                        and abs(float(o.get("t") or 0) - (a + at)) < 0.6 and str(o.get("text") or "").strip()
                        and _label_verified(beats, o, s["name"])), None)
            if lab is not None:
                p["callout"] = {"text": str(lab.get("text")), "sub": str(lab.get("sub") or ""),
                                "kind": str(lab.get("style")), "at": round(at + 0.15, 3),
                                "dur": round(max(0.8, dur - at - 0.35), 3), "label_t": float(lab.get("t") or 0)}
    return p


def _assign_transitions(fx, info, slots, cfg, beats, marks) -> None:
    sset = set(slots)
    cuts = [i for i in slots if i + 1 in sset]
    placed: list = []
    for spec in cfg["transitions"]:
        tid, meta = spec["id"], TRANSITIONS[spec["id"]]
        gap = spec["min_gap_s"] if spec["min_gap_s"] is not None else 15.0
        if spec["max"] <= 0:
            continue

        def ok(i):
            a, b = fx[i], fx[i + 1]
            if a.get("out") or b.get("in"):
                return False
            need_a = meta["out"] + (TRANSITIONS[a["in"][0]]["in"] if a.get("in") else 0) + 0.6
            need_b = meta["in"] + (TRANSITIONS[b["out"][0]]["out"] if b.get("out") else 0) + 0.6
            if info[i]["dur"] < need_a or info[i + 1]["dur"] < need_b:
                return False
            if b.get("t") == "freeze_punch" and b["tp"].get("at", 1) < meta["in"] + 0.3:
                return False
            c = info[i + 1]["start"]
            return not any(abs(c - p) < gap for p in placed)

        def cut_t(i):
            return info[i + 1]["start"]

        state = {"n": 0}

        def put(s):
            i = s["i"]
            fx[i]["out"] = [tid, meta["out"]]
            fx[i + 1]["in"] = [tid, meta["in"]]
            placed.append(cut_t(i))
            state["n"] += 1
            if meta["at"] == "out":
                marks.setdefault(i, []).append([round(max(0.0, info[i]["dur"] - meta["out"]), 3), meta["sound"],
                                                meta["db"]])
            else:
                marks.setdefault(i + 1, []).append([0.0, meta["sound"], meta["db"]])

        # a cut that falls in the pause after a sentence: the only kind of cut a transition may sit on at random
        on_gap = [i for i in cuts if any(g0 - 0.35 <= cut_t(i) <= g1 + 0.35 for g0, g1 in beats["gaps"])]
        at = spec["at"]
        if at == "sparse_any":
            _spread_pick([info[i] for i in (on_gap or cuts)], spec["max"], lambda s: ok(s["i"]), put)
        else:
            moments = {"chapter": beats["chapters"], "time_jump": beats["time_jumps"], "reveal": beats["reveals"],
                       "hook_end": [beats["hook_end"]]}.get(at, [])
            reach = {"chapter": 4.0, "time_jump": 2.0, "reveal": 1.5, "hook_end": 5.0}.get(at, 2.0)
            best = {}                                          # the nearest usable cut to each moment
            for m in moments:
                near = [i for _d, i in sorted((abs(cut_t(i) - m), i) for i in cuts if abs(cut_t(i) - m) <= reach)
                        if ok(i)]
                if near:
                    best[near[0]] = info[near[0]]
            # more moments than the cap: spread over the film instead of spending the cap in the first minutes
            _spread_pick(list(best.values()), spec["max"], lambda s: ok(s["i"]), put)
            if state["n"] < spec["min"]:                       # signature minimum: sentence-end cuts make it up
                _spread_pick([info[i] for i in (on_gap or cuts)], spec["min"] - state["n"], lambda s: ok(s["i"]),
                             put)


# ═════════════════════════════════════════ fragments ═════════════════════════════════════════════════════════════
def grade(fx) -> str:
    """The slot's grade fragment (",..."); "" keeps the channel grade (natural / unknown)."""
    if not isinstance(fx, dict):
        return ""
    g = GRADES.get(str(fx.get("grade") or ""), "")
    return ("," + g) if g else ""


def _persp(z: str, cx: str = "0.5", cy: str = "0.5", sx: str = "0", sy: str = "0") -> str:
    """A perspective crop-zoom: zoom z (>= 1) about (cx, cy), window shifted by (sx, sy) — fractions of W/H. The
    shift must stay inside the zoom margin (perspective repeats edge pixels outside the picture)."""
    l = f"(({cx})*(1-1/({z}))+({sx}))"
    t = f"(({cy})*(1-1/({z}))+({sy}))"
    r = f"({l}+1/({z}))"
    b = f"({t}+1/({z}))"
    return (f",perspective=x0='W*{l}':y0='H*{t}':x1='W*{r}':y1='H*{t}':x2='W*{l}':y2='H*{b}':"
            f"x3='W*{r}':y3='H*{b}':interpolation=cubic:sense=source:eval=frame")


def push(fx, default):
    """The camera move of a styled footage slot (smoothstep), with the geometric half of a whip / zoom transition."""
    if not isinstance(fx, dict):
        return default
    N = _frames(fx.get("d") or 3.0)
    N1 = max(1, N - 1)
    p = str(fx.get("push") or "slow_in")
    a = float(fx.get("pz") if fx.get("pz") is not None else 0.035)
    t = fx.get("t")
    prog = f"clip((on-1)/{N1},0,1)"                      # perspective: on = frame index + 1 (5.1 and 8.x)
    z, sx, sy, cx, cy = "1", "0", "0", "0.5", "0.5"
    if t in ("freeze_punch", "punch_detail"):
        p = "none"                                             # these move the picture themselves (vf)
    if p == "alternate":                                       # prepare() resolves it per shot; a bare fx still moves
        p = "slow_in" if int(fx.get("seed") or 0) % 2 == 0 else "slow_out"
    if p == "slow_in":
        z = f"(1+{_f(a)}*{_ss(prog)})"
    elif p == "slow_out":
        z = f"(1+{_f(a)}*(1-{_ss(prog)}))"
    elif p == "drift_lateral":
        z = "1.06"
        sx = f"({_f(0.024 * int(fx.get('dir') or 1))}*(2*{_ss(prog)}-1))"
    elif p == "handheld_micro":
        ph = int(fx.get("seed") or 0)
        z = "1.03"
        sx = (f"(0.0042*sin(on*{_f(2 * math.pi * 0.31 / FPS, 5)}+{_f(ph % 7)})"
              f"+0.0025*sin(on*{_f(2 * math.pi * 0.83 / FPS, 5)}+{_f(ph % 5)}))")
        sy = (f"(0.0036*sin(on*{_f(2 * math.pi * 0.27 / FPS, 5)}+{_f(ph % 11)})"
              f"+0.0022*sin(on*{_f(2 * math.pi * 0.71 / FPS, 5)}+{_f(ph % 3)}))")
    elif p not in ("none",):                                   # a retired / unknown move: today's slow push-in
        z = f"(1+{_f(a)}*{_ss(prog)})"
    zs, extra_x = [z], []
    for half in ("out", "in"):
        tr = fx.get(half)
        if not tr or tr[0] not in ("zoom_through", "whip_blur"):
            continue
        k = max(2, int(round(float(tr[1]) * FPS)))
        q = f"clip((on-{N - k})/{k},0,1)" if half == "out" else f"clip(1-(on-1)/{k},0,1)"   # last / first frame = 1
        if tr[0] == "zoom_through":
            zs.append(f"(1+0.32*pow({q},3))")
        else:
            zs.append(f"(1+0.12*pow({q},2))")
            d = int(fx.get("dir") or 1)
            sgn = d if half == "out" else -d
            extra_x.append(f"({_f(0.05 * sgn)}*pow({q},2))")
    # before the move: it works on the source cadence (a speed ramp interpolates its own frames: never twice)
    sm = SMOOTH if fx.get("smooth") and t != "speed_ramp" else ""
    if len(zs) == 1 and zs[0] == "1" and not extra_x and sx == "0" and sy == "0":
        return sm
    zz = "*".join(zs)
    sxx = "+".join([sx] + extra_x) if extra_x else sx
    return sm + _persp(zz, cx, cy, sxx, sy)


# look.fx.smooth: drop the repeated frames of a 24/25 fps source (or of a slowed shot) and motion-interpolate back
# to 30 (scene-change aware, so a cut inside the shot is not smeared); tpad keeps the slot length exact
SMOOTH = (",mpdecimate=hi=768:lo=320:frac=0.33:max=1,"
          f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1:scd=fdiff:scd_threshold=8,"
          f"fps={FPS},tpad=stop_mode=clone:stop_duration=2")      # fps: minterpolate leaves pts gaps (measured)


def _halation(amount: float, tag: str = "hl") -> str:
    """Film halation: highlights bleed a red-orange fringe (quarter-res blur, screen in RGB).
    Up to amount 0.31 (every look adapt writes: halation_soft 0.3, the tragedy cap) the screen is done SMALL, where the
    glow is built, and only its difference to the small picture goes up to full size — a signed tv-range YUV delta
    (grainextract -> 128 = no change; +2 puts the luma zero 125.9 back on 128) merged onto the untouched yuv420p
    picture: the 1080p picture never goes through RGB. Measured 10-03 (build/fx LOG F3): 3.4 s -> 0.7 s CPU per 3 s
    slot, mean dE2000 0.7-1.0 to the full-size RGB screen. Stronger (hand-set) halation keeps the full-size screen:
    its delta would clip at 127."""
    o = max(0.05, min(1.0, float(amount) * 1.6))
    if o <= 0.5:
        return (f",format=yuv420p,split[{tag}a][{tag}b];[{tag}b]scale=480:270:flags=area,format=gbrp,"
                f"split[{tag}c][{tag}d];[{tag}d]curves=all='0/0 0.72/0 1/1',gblur=sigma=5,"
                f"colorchannelmixer=rr=1:rg=0:rb=0:gr=0.42:gg=0:gb=0:br=0.10:bg=0:bb=0[{tag}g];"
                f"[{tag}c]split[{tag}e][{tag}f];[{tag}e][{tag}g]blend=all_mode=screen:all_opacity={_f(o, 3)}[{tag}s];"
                f"[{tag}s][{tag}f]blend=all_mode=grainextract,"
                f"scale={W}:{H}:flags=bicubic:out_color_matrix=bt709:out_range=tv,format=yuv420p,lutyuv=y='val+2'"
                f"[{tag}u];[{tag}a][{tag}u]blend=all_mode=grainmerge")
    return (f",format=gbrp,split[{tag}a][{tag}b];[{tag}b]scale=480:270:flags=area,curves=all='0/0 0.72/0 1/1',"
            f"gblur=sigma=5,colorchannelmixer=rr=1:rg=0:rb=0:gr=0.42:gg=0:gb=0:br=0.10:bg=0:bb=0,"
            f"scale={W}:{H}:flags=bicubic[{tag}g];[{tag}a][{tag}g]blend=all_mode=screen:all_opacity={_f(o, 3)}")


def _ink_curves(dark: str, light: str, mid: float = 0.45) -> str:
    """curves mapping black -> dark ink and white -> light ink (gbrp input), a little denser in the mids."""
    d, l = _rgb(dark), _rgb(light)
    parts = []
    for ch, c0, c1 in zip("rgb", d, l):
        m = c0 + (c1 - c0) * mid
        parts.append(f"{ch}='0/{_f(c0 / 255, 3)} 0.5/{_f(m / 255, 3)} 1/{_f(c1 / 255, 3)}'")
    return "curves=" + ":".join(parts)


_GRAY_MIX = "colorchannelmixer=rr=.30:rg=.59:rb=.11:gr=.30:gg=.59:gb=.11:br=.30:bg=.59:bb=.11"


def _treatment(tid: str, fx: dict, dur: float, N: int) -> str:
    p = fx.get("tp") or {}
    if tid == "duotone_era":
        return (f",eq=contrast=1.08:gamma=0.98,format=gbrp,{_GRAY_MIX},"
                f"{_ink_curves(p.get('dark') or _DEF_INKS['dark'], p.get('light') or _DEF_INKS['light'])}")
    if tid == "halftone":
        dk, lt = _rgb(p.get("dark") or _DEF_INKS["dark"]), _rgb(p.get("light") or _DEF_INKS["light"])
        per = 7.0
        u = f"(X+Y)*{_f(2 * math.pi / (per * math.sqrt(2)), 5)}"
        v = f"(X-Y)*{_f(2 * math.pi / (per * math.sqrt(2)), 5)}"
        pat = f"255*(0.5+0.25*(cos({u})+cos({v})))"
        return (f",eq=contrast=1.15,format=gbrp,{_GRAY_MIX}[htl];"
                f"color=c=black:s={W}x{H}:r={FPS},format=gbrp,geq=r='{pat}':g='{pat}':b='{pat}',"
                f"trim=end_frame=1,loop=loop=-1:size=1[htp];"
                f"color=c={_hx(dk)}:s={W}x{H}:r={FPS},format=gbrp[hti];"
                f"color=c={_hx(lt)}:s={W}x{H}:r={FPS},format=gbrp[htw];"
                f"[htl][htp][hti][htw]threshold")
    if tid == "film_gate_weave":
        return (",crop=w=1896:h=1066:x='12+3*sin(n*0.91)+1.6*sin(n*2.37)':y='7+2*sin(n*1.31)+1.2*sin(n*3.17)',"
                f"scale={W}:{H}:flags=bicubic,setsar=1,eq=brightness='0.016*sin(n*1.93)+0.009*sin(n*5.3)':eval=frame,"
                "gblur=sigma=0.7,vignette=angle=PI/4.4")
    if tid == "vhs_tape":
        return (f",scale=560:{H}:flags=area,scale={W}:{H}:flags=bicubic,chromashift=cbh=5:crh=-4,"
                "eq=saturation=1.16:contrast=0.94:gamma=1.04,colorbalance=rs=0.03:bs=0.04,unsharp=7:3:0.55,"
                f"drawbox=x=0:y=ih-16:w=iw:h=16:color=black@0.45:t=fill,rgbashift=rh=2:bh=-2")
    if tid == "halation_hot":
        return (f",format=gbrp,split[hha][hhb];[hhb]scale=480:270:flags=area,curves=all='0/0 0.6/0 1/1',"
                f"gblur=sigma=7,colorchannelmixer=rr=1:rg=0:rb=0:gr=0.42:gg=0:gb=0:br=0.10:bg=0:bb=0,"
                f"lutrgb=r='val*1.9':g='val*1.9':b='val*1.9',"
                f"scale={W}:{H}:flags=bicubic[hhg];[hha][hhg]blend=all_mode=screen:all_opacity=0.95")
    if tid == "tiltshift_miniature":
        m = "255*clip((abs(Y/H-0.56)-0.11)*3.4,0,1)"
        mc = "255*clip((abs(Y/(H*SH)-0.56)-0.11)*3.4,0,1)"           # chroma planes: half height
        return (f",split[tsa][tsb];[tsb]scale=640:360:flags=area,gblur=sigma=3.5,scale={W}:{H}:flags=bicubic[tsl];"
                f"color=c=black:s={W}x{H}:r={FPS},format=yuv420p,geq=lum='{m}':cb='{mc}':cr='{mc}',"
                f"trim=end_frame=1,loop=loop=-1:size=1[tsm];[tsa][tsl][tsm]maskedmerge,eq=saturation=1.32:contrast=1.07")
    if tid == "speed_ramp":
        a0, r, s = float(p.get("at") or dur * 0.4), 0.35, 0.5
        k = _f(1 / s - 1)
        expr = (f"if(lt(T,{_f(a0)}),T,if(lt(T,{_f(a0 + r)}),T+{k}*(T-{_f(a0)})*(T-{_f(a0)})/{_f(2 * r)},"
                f"{_f(a0 + r + (1 / s - 1) * r / 2)}+(T-{_f(a0 + r)})/{_f(s)}))")
        # the slowed part is motion-interpolated: mpdecimate drops a 24/25 fps source's repeated frames first (they
        # would become 2-frame holds), minterpolate builds the in-between frames on the ramped clock, fps closes its
        # pts gaps (review 10-03: framerate's blend over 24/25 fps sources gave duplicate pairs, then 2.6 steps)
        return (",mpdecimate=hi=768:lo=320:frac=0.33:max=1"
                f",setpts='({expr})/TB',minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1:"
                f"scd=fdiff:scd_threshold=8,fps={FPS},tpad=stop_mode=clone:stop_duration=2")
    if tid == "freeze_punch":
        nf = max(1, min(N - 8, int(round(float(p.get("at") or dur * 0.4) * FPS))))
        cx, cy = _f(p.get("cx", 0.5), 3), _f(p.get("cy", 0.45), 3)
        z = f"(1+0.13*{_ss(f'clip((on-1-{nf})/14,0,1)')})"
        return (f",trim=end_frame={nf + 1},tpad=stop_mode=clone:stop_duration={_f(dur + 1, 2)}{_persp(z, cx, cy)},"
                f"eq=saturation='1-0.55*clip((n-{nf})/8,0,1)':brightness='0.22*max(0,1-abs(n-{nf})/2.5)':eval=frame")
    if tid == "punch_detail":
        bf = max(0, int(round(float(p.get("at") or dur * 0.35) * FPS)))
        cx, cy = _f(p.get("cx", 0.5), 3), _f(p.get("cy", 0.45), 3)
        z = f"(1+0.36*{_ss(f'clip((on-1-{bf})/16,0,1)')}+0.02*clip((on-1)/{max(1, N - 1)},0,1))"
        return _persp(z, cx, cy) + ",vignette=angle=PI/5"
    return ""


def _trans(tid: str, half: str, secs: float, N: int, tag: str) -> str:
    """One transition half. out: the last k frames of the slot; in: the first k frames."""
    k = max(1, int(round(float(secs) * FPS)))

    def prog(var: str) -> str:                                 # 1.0 on the frames touching the cut
        if half == "out":
            return f"clip(({var}-{N - k}+1)/{k},0,1)"          # 0 -> 1 into the cut (last frame = 1)
        return f"clip(1-{var}/{k},0,1)"                         # 1 -> 0 out of the cut (frame 0 = 1)
    q = prog("n")                                              # eq / timeline expressions: frame number n
    win = f"gte(n,{N - k})" if half == "out" else f"lt(n,{k})"
    if tid == "flash_white":
        e = f"pow({q},1.6)"
        return f",eq=brightness='0.92*{e}':saturation='1-{e}':contrast='1-0.35*{e}':eval=frame:enable='{win}'"
    if tid == "dip_black":
        st = (N - k) / FPS
        return (f",fade=t=out:st={_f(st, 3)}:d={_f(k / FPS, 3)}" if half == "out"
                else f",fade=t=in:st=0:d={_f(k / FPS, 3)}")
    if tid in ("whip_blur", "zoom_through"):
        out, sv = [], ("0" if tid == "whip_blur" else "-1")
        steps = (6, 16, 36) if tid == "whip_blur" else (3, 8, 16)
        thirds = [(j * k // 3, (j + 1) * k // 3) for j in range(3)]
        for (j0, j1), sg in zip(thirds, steps if half == "out" else steps[::-1]):
            if j1 <= j0:
                continue
            lo, hi = (N - k + j0, N - k + j1) if half == "out" else (j0, j1)
            out.append(f",gblur=sigma={sg}:sigmaV={sv}:enable='between(n,{lo},{hi - 1})'")
        return "".join(out)
    if tid == "leak_burst":
        # a light blob (hot core + wide glow) drawn ONCE at 384x216, its strength ramped per frame with eq on the
        # small picture, scaled up and screen-blended in RGB only inside the window — cheap at 1080p
        bw, bh = 384, 216
        bx, by, core, glow, cc, gc, peak = 0.02, 0.58, 0.16, 0.60, (1.0, 0.86, 0.72), (0.98, 0.52, 0.36), 0.8

        def gauss(rad):
            return (f"exp(-((X-{_f(bx * bw, 1)})*(X-{_f(bx * bw, 1)})+(Y-{_f(by * bh, 1)})*(Y-{_f(by * bh, 1)}))"
                    f"/{_f(2 * (rad * bw) ** 2, 1)})")
        ch = [f"255*min(1,{_f(cc[j])}*{gauss(core)}+{_f(gc[j] * 0.85)}*{gauss(glow)})" for j in range(3)]
        e = f"({_f(peak)}*{_ss(q)})"
        return (f",format=gbrp[{tag}a];color=c=black:s={bw}x{bh}:r={FPS},format=gbrp,"
                f"geq=r='{ch[0]}':g='{ch[1]}':b='{ch[2]}',trim=end_frame=1,loop=loop=-1:size=1,format=yuv444p,"
                f"eq=contrast='{e}':brightness='0.5*({e}-1)':saturation='{e}':eval=frame,"
                f"scale={W}:{H}:flags=bicubic,format=gbrp[{tag}b];"
                f"[{tag}a][{tag}b]blend=all_mode=screen:shortest=1:enable='{win}',"
                f"eq=brightness='0.07*{e}':gamma_r='1+0.22*{e}':gamma_b='1-0.12*{e}':eval=frame:enable='{win}'")
    if tid == "glitch_slice":
        out = [f",rgbashift=rh=-22:bh=22:gv=6:enable='{win}'"]
        out.append(f",split[{tag}a][{tag}b];[{tag}b]crop=iw:150:0:430[{tag}c];"
                   f"[{tag}a][{tag}c]overlay=x=64:y=430:enable='{win}*not(mod(n,2))'")
        out.append(f",split[{tag}d][{tag}e];[{tag}e]crop=iw:96:0:770[{tag}f];"
                   f"[{tag}d][{tag}f]overlay=x=-48:y=770:enable='{win}*mod(n,2)'")
        return "".join(out)
    if tid == "crt_off":
        # the picture collapses to a bright line (out) / opens from one (in): geq, only in the window
        # perspective squeezes the picture into a band (it smears the edge rows outside it), then per-frame black
        # boxes cover everything outside the band — the band sizes are computed here, frame by frame
        frames_w = range(N - k, N) if half == "out" else range(0, k)
        boxes, ky, kx = [], {}, {}
        for j in frames_w:
            qq = min(1.0, max(0.0, (j - (N - k) + 1) / k if half == "out" else 1 - j / k))
            sy = max(0.006, 1 - qq * qq * (3 - 2 * qq))
            hx = 1.0 if qq < 0.75 else max(0.02, 1 - ((qq - 0.75) / 0.25) ** 2)
            ky[j], kx[j] = sy, hx
            bh_ = int(round(H * sy))
            top = max(0, (H - bh_) // 2)
            bw_ = int(round(W * hx))
            left = max(0, (W - bw_) // 2)
            if top > 0:
                boxes.append(f"drawbox=x=0:y=0:w=iw:h={top}:color=black:t=fill:enable='eq(n,{j})'")
                boxes.append(f"drawbox=x=0:y={top + bh_}:w=iw:h=ih-{top + bh_}:color=black:t=fill:enable='eq(n,{j})'")
            if left > 0:
                boxes.append(f"drawbox=x=0:y=0:w={left}:h=ih:color=black:t=fill:enable='eq(n,{j})'")
                boxes.append(f"drawbox=x={left + bw_}:y=0:w=iw-{left + bw_}:h=ih:color=black:t=fill:enable='eq(n,{j})'")

        def table(vals):                                       # a per-frame value as nested ifs on `on`
            ex = "1"
            for j in sorted(vals):
                ex = f"if(eq(on,{j + 1}),{_f(vals[j], 4)},{ex})"     # on = frame index + 1
            return ex
        sy_e, sx_e = table(ky), table(kx)
        y0, y1 = f"H*(1-{sy_e})/2", f"H*(1+{sy_e})/2"
        x0, x1 = f"W*(1-{sx_e})/2", f"W*(1+{sx_e})/2"
        persp = (f",perspective=x0='{x0}':y0='{y0}':x1='{x1}':y1='{y0}':x2='{x0}':y2='{y1}':x3='{x1}':y3='{y1}':"
                 f"interpolation=linear:sense=destination:eval=frame:enable='{win}'")
        return (persp + f",eq=brightness='0.30*{_ss(q)}':contrast='1+0.5*{_ss(q)}':eval=frame:enable='{win}'"
                + "".join("," + b for b in boxes))
    return ""


def _frame(frame: str, fx: dict) -> str:
    if frame == "scope_239" or frame == "scope_200":
        b = SAFE_AREA[frame][1]
        return (f",drawbox=x=0:y=0:w=iw:h={b}:color=black:t=fill,"
                f"drawbox=x=0:y=ih-{b}:w=iw:h={b}:color=black:t=fill")
    if frame == "pillar_43_on_blurred_self":
        # the 4:3 window prepare() measured per shot (faces / detail; the centre when the source has side bars)
        try:
            px = max(0, min(480, int(fx.get("px", 240))))
        except (TypeError, ValueError):
            px = 240
        return (f",split[pla][plb];[plb]scale=480:270:flags=area,gblur=sigma=12,eq=brightness=-0.40:saturation=0.45,"
                f"scale={W}:{H}:flags=bicubic,"
                "drawbox=x=220:y=0:w=20:h=ih:color=black@0.28:t=fill,drawbox=x=230:y=0:w=10:h=ih:color=black@0.30:t=fill,"
                "drawbox=x=1680:y=0:w=20:h=ih:color=black@0.28:t=fill,drawbox=x=1680:y=0:w=10:h=ih:color=black@0.30:t=fill"
                f"[plg];[pla]crop=1440:1080:{px}:0[plf];[plg][plf]overlay=240:0")
    if frame == "inset_keyline":
        pal = fx.get("pal") or {}
        rule = _hx(_rgb(pal.get("rule") or "#8A857C"))
        ground = _hx(_rgb(pal.get("ground") or "#0D0E10"))
        return (f",scale=1696:952:flags=lanczos,setsar=1,pad=1700:956:2:2:color={rule},"
                f"pad={W}:{H}:110:62:color={ground}")
    if frame == "film_gate":
        r, e = 40, 6
        d = f"(hypot(max(abs(X-960)-{896 - r},0),max(abs(Y-540)-{504 - r},0))-{r})"
        m = f"clip(0.5-{d}/{e},0,1)*(1-0.24*clip(1+{d}/70,0,1))"           # the gate's light, 0..1
        # a black layer with alpha 1-m drawn ONCE and overlaid in YUV = the same picture as multiplying by m in RGB
        # (black is Y 16 / UV 128), without the 1080p RGB round trip: 3.5 s -> 0.8 s CPU per 3 s slot (LOG F3)
        return (f",scale=1792:1008:flags=lanczos,setsar=1,pad={W}:{H}:64:36:color=black[fga];"
                f"color=c=black:s={W}x{H}:r={FPS},format=yuva420p,geq=lum=16:cb=128:cr=128:a='255*(1-{m})',"
                f"trim=end_frame=1,loop=loop=-1:size=1[fgm];[fga][fgm]overlay=0:0:shortest=1")
    return ""


def _weave_light() -> str:
    return (",crop=w=1904:h=1072:x='8+1.4*sin(n*0.83)+0.8*sin(n*2.21)':y='4+1.1*sin(n*1.17)+0.6*sin(n*2.93)',"
            f"scale={W}:{H}:flags=bicubic,setsar=1")


def vf(fx, dur) -> str:
    """Halation, treatment, transition halves and frame of a styled slot (after the grade, before format=yuv420p).
    Exact slot length: nothing here drops or adds frames except the retimes, which end in tpad clone under -t."""
    if not isinstance(fx, dict):
        return ""
    N = _frames(dur)
    t = fx.get("t") if fx.get("t") in TREATMENTS else None
    fin = fx.get("fin") or {}
    parts = []
    if fin.get("hal") and t not in GRAPHIC_T and t not in ("halation_hot", "vhs_tape", "spot_colour"):
        parts.append(_halation(float(fin["hal"])))
    if t:
        parts.append(_treatment(t, fx, float(dur), N))
    if fin.get("weave") and t not in GRAPHIC_T and t not in ("film_gate_weave",):
        parts.append(_weave_light())
    for half, tag in (("out", "xo"), ("in", "xi")):
        tr = fx.get(half)
        if tr and tr[0] in TRANSITIONS:
            parts.append(_trans(tr[0], half, float(tr[1]), N, tag))
    frame = fx.get("frame") if fx.get("frame") in SAFE_AREA else "full"
    if t and TREATMENTS[t].get("own_ground") and frame not in ("scope_239", "scope_200"):
        frame = "full"
    parts.append(_frame(frame, fx))
    return "".join(p for p in parts if p)


# ═════════════════════════════════════════ finish (_final_mux) ═══════════════════════════════════════════════════
def finish(job_style, filters, last, no_dust_ranges):
    """Film grain over the footage windows (grainmerge: luma only, never in the segments) and the finish vignette."""
    mv = _engine_for(job_style)
    look = _style_info(mv, job_style).get("look") or {}
    raw = look.get("fx")
    if not raw:
        return filters, last
    fin = _finish_cfg((raw if isinstance(raw, dict) else {}).get("finish"))
    filters = list(filters)
    # both finish parts belong to the footage: off inside the scene windows (kit, maps, graphics keep their own
    # surfaces — a lens vignette over a map or a corner HUD reads as a mistake; review 10-03)
    gate = ""
    if no_dust_ranges:
        expr = "+".join(f"between(t,{float(a):.2f},{float(b):.2f})" for a, b in no_dust_ranges)
        gate = f":enable='not({expr})'"
    if fin["grain"] != "none" and fin["grain_amount"] > 0:
        # measured 10-03 on a 60 s fixture (build/fx LOG step 5): grain is bits and encode time — the same noise
        # drawn at 720p and scaled up costs ~5x the bitrate of pixel-fine noise (bigger grain = the mid frequencies
        # x264 keeps), gblur on the grain plane cost 7 s per minute. So: fine = luma noise straight on the picture
        # (cheapest), 35mm = noise drawn at 1600x900 and scaled up (a slightly bigger, softer grain); amount 0..1 ->
        # noise strength 2..8; gated to the footage windows (scene windows keep their own surfaces).
        # Since the 10-03 review grain is a HAND switch only (look.fx.finish.grain): lookreg.fx no longer offers it
        # (barely visible after a YouTube re-encode, +60-100 % final-mux CPU and +70-110 % file size).
        amt = fin["grain_amount"]
        s = max(2, int(round(2 + 6 * amt)))
        if fin["grain"] == "35mm":
            filters.append(f"color=c=black:s=1600x900:r={FPS},lutyuv=y=128:u=128:v=128,noise=c0s={s}:c0f=t,"
                           f"scale={W}:{H}:flags=bicubic[fxgn]")
            filters.append(f"[{last}][fxgn]blend=all_mode=grainmerge:shortest=1{gate}[fxgr]")
        else:
            filters.append(f"[{last}]noise=c0s={s}:c0f=t{gate}[fxgr]")
        last = "fxgr"
    if fin["vignette"] in ("soft", "heavy"):
        # a black layer whose alpha is drawn ONCE (geq + loop) and overlaid: 1.4 s per minute where the vignette
        # filter took 5.6 s; darkens luma and chroma together like a lens
        r0, wd, k = (0.55, 0.85, 0.42) if fin["vignette"] == "soft" else (0.32, 0.85, 0.72)
        q = f"clip((hypot((X-{W // 2})/{W // 2},(Y-{H // 2})/{int(H * 0.65)})-{_f(r0)})/{_f(wd)},0,1)"
        filters.append(f"color=c=black:s={W}x{H}:r={FPS},format=yuva420p,"
                       f"geq=lum=16:cb=128:cr=128:a='255*{_f(k)}*{_ss(q)}',trim=end_frame=1,loop=loop=-1:size=1[fxvm]")
        filters.append(f"[{last}][fxvm]overlay=0:0:shortest=1{gate},format=yuv420p[fxvg]")
        last = "fxvg"
    return filters, last


# ═════════════════════════════════════════ cinema.py helpers ═════════════════════════════════════════════════════
def _plan_fx(job) -> dict:
    d = _read_json(Path(job) / "fx_plan.json", {})
    return d if isinstance(d, dict) else {}


def cinema_skip(job) -> set:
    """Plan indices cinema._treat must not wrap again: every styled slot, except an untreated archive slot whose
    look asks for dust (cinema may still lay its archive dust on that one — and nothing else)."""
    out = set()
    for k, v in _plan_fx(job).items():
        try:
            i = int(k)
        except ValueError:
            continue
        if isinstance(v, dict) and not v.get("dust_ok"):
            out.add(i)
    return out


def fx_for(job, idx):
    """The fx of one slot (job/fx_plan.json), None when the slot is not styled."""
    v = _plan_fx(job).get(str(int(idx)))
    return v if isinstance(v, dict) else None


# ═════════════════════════════════════════ self-check + demo ═════════════════════════════════════════════════════
def _all_fragments() -> dict:
    """{name: fragment} of every frame, grade, push, treatment, transition half and finish chain (for check_vf)."""
    out = {}
    base = {"v": VERSION, "d": 3.0, "frame": "full", "grade": "natural", "push": "slow_in", "pz": 0.035, "dir": 1,
            "seed": 5, "pal": {"rule": "#8A857C", "ground": "#0D0E10"}}
    for g in GRADES:
        out[f"grade:{g}"] = grade(dict(base, grade=g))
    for f in FRAMES:
        out[f"frame:{f}"] = vf(dict(base, frame=f), 3.0)
    for p in PUSHES:
        out[f"push:{p}"] = push(dict(base, push=p, beat=1.0), "")
    tp = {"dark": "#161B22", "light": "#ECE3D0", "paper": "#F2EDE3", "ground": "", "rot": 0.02, "key": "#E8E2D4",
          "hue": "#C8102E", "at": 1.2, "cx": 0.5, "cy": 0.45}
    for t in TREATMENTS:
        out[f"treat:{t}"] = push(dict(base, t=t, tp=tp), "") + vf(dict(base, t=t, tp=tp), 3.0)
    for x, m in TRANSITIONS.items():
        out[f"trans:{x}"] = push(dict(base, out=[x, m["out"]], **{"in": [x, m["in"]]}), "") + \
            vf(dict(base, out=[x, m["out"]], **{"in": [x, m["in"]]}), 3.0)
    out["finish:halation"] = vf(dict(base, fin={"hal": 0.3}), 3.0)
    out["finish:halation_strong"] = vf(dict(base, fin={"hal": 0.5}), 3.0)       # the full-size RGB screen path
    out["push:smooth"] = push(dict(base, smooth=True), "")
    out["finish:weave"] = vf(dict(base, fin={"weave": True}), 3.0)
    return out


def check() -> list:
    """Problems of every fragment on ffmpeg 5.1 ([] = fine)."""
    try:
        from lookreg.common import check_vf
    except ImportError:
        sys.path.insert(0, str(HERE))
        from lookreg.common import check_vf
    probs = []
    for name, frag in _all_fragments().items():
        for p in check_vf(frag):
            probs.append(f"{name}: {p}")
    return probs


_DEMO_FIX = Path.home() / ".frontier-learn" / "autostyle2" / "build" / "fx" / "fixtures"


def _demo_seg(mv, src: Path, out: Path, dur: float, fx: dict) -> Path:
    """One footage segment through the real make_video._render_footage_segment (what a job renders)."""
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        mv._render_footage_segment(src, dur, out, mv._video_dur(src), "", 0, fx=dict(fx, d=dur))
    return out


def _demo_grab(p: Path, sel: str, tw: int) -> list:
    """Frames of a clip as PIL images: sel = an ffmpeg select expression (frame numbers n)."""
    from PIL import Image
    th = tw * 9 // 16
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-vf",
                        f"select='{sel}',scale={tw}:{th}:flags=area:in_color_matrix=bt709:in_range=tv,format=rgb24",
                        "-vsync", "0", "-f", "rawvideo", "-"], capture_output=True)
    n = len(r.stdout) // (tw * th * 3)
    return [Image.frombytes("RGB", (tw, th), r.stdout[k * tw * th * 3:(k + 1) * tw * th * 3]) for k in range(n)]


def _demo_sheet(rows: list, cols: int, tw: int, out: Path, title: str) -> None:
    """rows = [(label, [PIL images])] -> one labelled contact sheet (JPEG)."""
    from PIL import Image, ImageDraw, ImageFont
    th = tw * 9 // 16
    lw = 230
    sheet = Image.new("RGB", (lw + cols * tw, 44 + len(rows) * (th + 6)), (14, 14, 15))
    d = ImageDraw.Draw(sheet)
    try:
        f1 = ImageFont.truetype(str(HERE / "assets" / "fonts" / "Inter-Bold.ttf"), 20)
        f2 = ImageFont.truetype(str(HERE / "assets" / "fonts" / "Inter-SemiBold.ttf"), 15)
    except OSError:
        f1 = f2 = ImageFont.load_default()
    d.text((12, 10), title, fill=(240, 240, 240), font=f1)
    import textwrap
    for r, (label, ims) in enumerate(rows):
        y = 44 + r * (th + 6)
        lines = [w for part in str(label).split("\n") for w in (textwrap.wrap(part, 26) or [""])]
        for k, line in enumerate(lines[:max(1, (th - 8) // 19)]):
            d.text((12, y + 8 + k * 19), line, fill=(225, 225, 225) if k == 0 else (150, 150, 150), font=f2)
        for c, im in enumerate(ims[:cols]):
            sheet.paste(im, (lw + c * tw, y))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=88)


def demo(argv: list) -> list:
    """python3 devices.py demo [out_dir] [clip_portrait clip_aerial clip_archive]: contact sheets of every frame x
    grade (3 shots), treatment, transition (cut frames + 4-frame strip), push (first / last frame) and finish part,
    rendered through make_video._render_footage_segment. Returns the sheet paths."""
    out = Path(argv[0]) if argv else (_DEMO_FIX.parent if _DEMO_FIX.parent.exists() else HERE / "preview" / "fx")
    clips = [Path(a) for a in argv[1:4]] if len(argv) >= 4 else [
        _DEMO_FIX / "nk_up_0146.mp4", _DEMO_FIX / "nk_yt_004_0.mp4", _DEMO_FIX / "ap_yt_003_2.mp4"]
    if not all(c.exists() for c in clips):
        print("demo needs three clips: python3 devices.py demo <out_dir> <portrait.mp4> <aerial.mp4> <archive.mp4>")
        return []
    sys.path.insert(0, str(HERE))
    import make_video as mv
    try:                                                       # "natural" = the documentary channel's grade
        import styles
        import motion
        styles.apply_to_engine(mv, motion)
        mv._GRADE = (getattr(mv, "FOOTAGE_GRADE", {}) or {}).get("documentary", "") or ""
    except Exception:                                          # noqa: BLE001 - natural then shows the raw shot
        pass
    work = out / "demo_work"
    tw = 384
    sheets = []
    base = {"v": VERSION, "frame": "full", "grade": "natural", "push": "slow_in", "pz": 0.035, "dir": 1, "seed": 5,
            "pal": {"rule": "#8A857C", "ground": "#0D0E10"}}
    mid = "eq(n\\,15)"
    # 1. frames x grades, one sheet per shot (0.6 s segments, frame 15)
    for ci, clip in enumerate(clips):
        rows = []
        for g in GRADES:
            ims = []
            for fr in FRAMES:
                p = _demo_seg(mv, clip, work / f"fg_{ci}_{g}_{fr}.mp4", 0.6, dict(base, frame=fr, grade=g, push="none"))
                ims += _demo_grab(p, mid, tw)
            rows.append((g, ims))
        sp = out / f"sheet_frames_grades_{ci + 1}_{clip.stem}.jpg"
        _demo_sheet(rows, len(FRAMES), tw, sp, f"fx frames x grades — {clip.name}   (columns: {', '.join(FRAMES)})")
        sheets.append(sp)
    # 2. treatments: three moments of each (25 / 55 / 85 % of a 3 s slot)
    tp = {"dark": _DEF_INKS["dark"], "light": _DEF_INKS["light"], "paper": "#F2EDE3", "ground": "", "rot": 0.02,
          "key": "#E8E2D4", "hue": "#C8102E", "at": 1.2, "cx": 0.5, "cy": 0.45}
    special = {"tiltshift_miniature": clips[1], "punch_detail": clips[1], "spot_colour": clips[0]}
    rows = []
    for t, meta in TREATMENTS.items():
        clip = special.get(t, clips[2] if meta["cls"] == "rescue" else clips[0])
        p = _demo_seg(mv, clip, work / f"tr_{t}.mp4", 3.0, dict(base, t=t, tp=tp))
        rows.append((f"{t}\n{meta['cls']}", _demo_grab(p, "eq(n\\,22)+eq(n\\,49)+eq(n\\,76)", tw)))
    sp = out / "sheet_treatments.jpg"
    _demo_sheet(rows, 3, tw, sp, "fx treatments — 25 % / 55 % / 85 % of a 3 s slot")
    sheets.append(sp)
    # 3. transitions: the last 4 frames of the out half + the first 4 of the in half (the cut is in the middle)
    rows = []
    for x, m in TRANSITIONS.items():
        a = _demo_seg(mv, clips[1], work / f"tx_{x}_out.mp4", 1.5, dict(base, out=[x, m["out"]]))
        b = _demo_seg(mv, clips[0], work / f"tx_{x}_in.mp4", 1.5, dict(base, **{"in": [x, m["in"]]}))
        rows.append((f"{x}\nout {m['out']} s / in {m['in']} s\nsound {m['sound']}",
                     _demo_grab(a, "gte(n\\,41)", 240) + _demo_grab(b, "lt(n\\,4)", 240)))
    sp = out / "sheet_transitions.jpg"
    _demo_sheet(rows, 8, 240, sp, "fx transitions — 4 frames before the cut | 4 frames after")
    sheets.append(sp)
    # 4. pushes: first / middle / last frame on a still picture (a held frame of the aerial)
    still = work / "still_aerial.mp4"
    if not still.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1", "-i", str(clips[1]), "-frames:v", "1", "-vf",
                        "loop=loop=119:size=1,setpts=N/30/TB", "-r", "30", "-c:v", "libx264", "-crf", "14",
                        "-pix_fmt", "yuv420p", str(still)], check=True, capture_output=True)
    rows = []
    for pu in PUSHES:
        p = _demo_seg(mv, still, work / f"pu_{pu}.mp4", 3.0, dict(base, push=pu, beat=1.0))
        rows.append((pu, _demo_grab(p, "eq(n\\,0)+eq(n\\,45)+eq(n\\,89)", tw)))
    sp = out / "sheet_pushes.jpg"
    _demo_sheet(rows, 3, tw, sp, "fx pushes — first / middle / last frame of a 3 s slot on a held picture")
    sheets.append(sp)
    # 5. finish: segment parts (halation, weave) + final-mux parts (grain fine / 35mm, vignettes) on a 1:1 crop
    rows = []
    for name, fin in (("halation 0.3 (segments)", {"hal": 0.3}), ("gate weave (segments)", {"weave": True})):
        p = _demo_seg(mv, clips[0], work / f"fin_{fin and list(fin)[0]}.mp4", 1.0, dict(base, push="none", fin=fin))
        rows.append((name, _demo_grab(p, mid, tw)))
    src = _demo_seg(mv, clips[0], work / "fin_src.mp4", 1.0, dict(base, push="none"))
    # (grain is a hand switch since 10-03, not a registry finish: not on the sheet)
    for name, fin in (("vignette soft (final mux)", {"vignette": "soft"}), ("vignette heavy (final mux)",
                                                                          {"vignette": "heavy"})):
        mv.STYLE_INFO["_fxdemo"] = {"look": {"fx": {"finish": fin}}}
        fl, last = finish("_fxdemo", [], "0:v", [])
        o = work / f"fin_{name.split(' (')[0].replace(' ', '_')}.mp4"
        if not o.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-filter_complex", ";".join(fl), "-map",
                            f"[{last}]", "-c:v", "libx264", "-preset", "medium", "-tune", "grain", "-crf", "20",
                            "-pix_fmt", "yuv420p", str(o)], check=True, capture_output=True)
        full = _demo_grab(o, mid, tw)
        crop = []
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(o), "-vf",
                            f"select='{mid}',crop={tw}:{tw * 9 // 16}:820:380,"
                            "format=rgb24", "-vsync", "0", "-f", "rawvideo", "-"], capture_output=True)
        if len(r.stdout) == tw * (tw * 9 // 16) * 3:
            from PIL import Image
            crop = [Image.frombytes("RGB", (tw, tw * 9 // 16), r.stdout)]
        rows.append((name, full + crop))
        mv.STYLE_INFO.pop("_fxdemo", None)
    sp = out / "sheet_finish.jpg"
    _demo_sheet(rows, 2, tw, sp, "fx finish — picture | 1:1 detail (halation / weave in the segments, vignette in the mux)")
    sheets.append(sp)
    for s in sheets:
        print(s)
    return sheets


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "check":
        pr = check()
        print("\n".join(pr) if pr else f"OK: {len(_all_fragments())} fragments pass the ffmpeg 5.1 allowlist")
        sys.exit(1 if pr else 0)
    elif cmd == "demo":
        demo(sys.argv[2:])
    else:
        print(__doc__)
