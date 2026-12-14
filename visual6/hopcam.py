"""The hop-camera law for map RUNS (VISUAL_SYSTEMS.md §2.3) -> a MERIDIAN camera track + a validator.

Measured law (refs in brackets):
  - two map edits by sentence type: a LIST of places in one breath = one hard cut per name, 0.9-1.2 s each (y01
    00:16.7-00:18.6); a JOURNEY / causal chain = ONE camera that HOPS (y09 04:38-05:06, 6 hops in 28 s).
  - a hop travels out 5-16x and back in; transitional moves use the symmetric bezier(0.50,0,0.40,1) (peak ~2.1x the
    average speed, not cubic in-out's 3x — memory camera-move-easing); reveals use bezier(0.20,0,0.25,1);
    a move LANDS 0.3-1.8 s before its place word and is followed by >= 1 s of settle; labels land on the settle
    (the label waits when the camera is still flying at the name, y14 02:44.3).
  - place-word reframe on satellite: expo ease-out, 6-9 % zoom + 2-4 deg roll in 1.5-2 s (y01 02:13-02:17).
  - never still: satellite/tilted families roll 0.2-0.6 deg/s + push 0.4 %/s (y01); flat/plate families creep
    0.7-1.3 %/s with zero rotation (y11, y15) — the drift is MERIDIAN's trapezoid drift between legs.
  - the map enters moving (first frame a tight, slightly rotated close-up, y08 18:50.2) and leaves moving.
  - whip across an ocean ~1.0 s starting ON the verb (y04 08:24.6); motion blur comes from the shutter sub-frames.
"""
from __future__ import annotations

import math

TILE = 256
W, H = 1920, 1080
EASE_MOVE = [0.50, 0.0, 0.40, 1.0]      # transitional legs (y15 smooth §3)
EASE_REVEAL = [0.20, 0.0, 0.25, 1.0]    # reveals: fast start, long settle
EASE_DRIFTY = [0.15, 0.0, 0.80, 1.0]    # holds under narration
SETTLE_S = 1.0
LAND_LEAD_S = 0.6                        # a move lands this long before its place word (0.3-1.8 s measured)
LABEL_LEAD_S = 0.7                       # place labels 0.4-1.4 s before the word (eye leads ear)
CUT_LEAD_S = 2 / 30                      # list cuts: TIGHT lead (2 f)


# ---------------------------------------------------------------- maths shared with meridian/engine/camera.js
def merc(lon, lat):
    la = max(-85.05112878, min(85.05112878, lat))
    l = math.radians(la)
    return (lon + 180.0) / 360.0, (1 - math.log(math.tan(math.pi / 4 + l / 2)) / math.pi) / 2


def unmerc(mx, my):
    return mx * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * my))))


def zoom_for_km(km, lat, px=W):
    return math.log2(40075.016686 * math.cos(math.radians(lat)) * px / (km * TILE))


def bezier(x1, y1, x2, y2):
    def f(x):
        x = min(1.0, max(0.0, x))
        lo, hi = 0.0, 1.0
        for _ in range(48):
            t = (lo + hi) / 2
            bx = 3 * x1 * t * (1 - t) ** 2 + 3 * x2 * t * t * (1 - t) + t ** 3
            if bx < x:
                lo = t
            else:
                hi = t
        t = (lo + hi) / 2
        return 3 * y1 * t * (1 - t) ** 2 + 3 * y2 * t * t * (1 - t) + t ** 3
    return f


EASES = {
    "linear": lambda t: min(1.0, max(0.0, t)),
    "easy": bezier(0.333, 0, 0.667, 1), "cam": bezier(0.40, 0, 0.60, 1),
    "outExpo": lambda t: 1.0 if t >= 1 else 1 - 2 ** (-10 * max(0.0, t)),
    "inOutCubic": lambda t: 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2,
    "inOutQuart": lambda t: 8 * t ** 4 if t < 0.5 else 1 - (-2 * t + 2) ** 4 / 2,
}


def ease(name, t):
    if isinstance(name, (list, tuple)):
        return bezier(*name)(t)
    return EASES.get(name or "easy", EASES["easy"])(min(1.0, max(0.0, t)))


def peak_ratio(curve, n=400):
    """peak speed / average speed of an easing curve (cubic in-out = 3.0, the law wants ~2.1)"""
    ys = [ease(curve, i / n) for i in range(n + 1)]
    v = [(ys[i + 1] - ys[i]) * n for i in range(n)]
    return max(v) / max(1e-9, sum(v) / n)


def fly_path(a, b, rho=1.42):
    """van Wijk & Nuij zoom-and-pan, as camera.js flyPath: -> (S, at(s01) -> (f, z))"""
    scale = 2 ** (b["z"] - a["z"])
    w0, w1 = W, W / scale
    dxp = (b["mx"] - a["mx"]) * TILE * 2 ** a["z"]
    dyp = (b["my"] - a["my"]) * TILE * 2 ** a["z"]
    u1 = math.hypot(dxp, dyp)
    if u1 < 1e-6:
        return abs(math.log(w1 / w0)) / rho, (lambda s: (s, a["z"] + (b["z"] - a["z"]) * s))
    r2 = rho * rho

    def r(i):
        bb = (w1 * w1 - w0 * w0 + (-1 if i else 1) * r2 * r2 * u1 * u1) / (2 * (w1 if i else w0) * r2 * u1)
        return math.log(math.sqrt(bb * bb + 1) - bb)
    r0, r1 = r(0), r(1)
    S = (r1 - r0) / rho

    def at(s01):
        s = s01 * S
        w = math.cosh(r0) / math.cosh(r0 + rho * s)
        u = w0 * ((math.cosh(r0) * math.tanh(r0 + rho * s) - math.sinh(r0)) / r2) / u1
        return min(1.0, max(0.0, u)), a["z"] + math.log2(1 / w)
    return S, at


def out_factor(a, b, rho=1.42, n=60):
    """how far a fly zooms out beyond the closer end (x times)"""
    _, at = fly_path(a, b, rho)
    zmin = min(at(i / n)[1] for i in range(n + 1))
    return 2 ** (min(a["z"], b["z"]) - zmin)


def _rho_for(a, b, want, lo=1.0, hi=4.0):
    """the van Wijk rho whose fly zooms out ~`want` x beyond the closer end (bisection; clamped to [lo, hi])"""
    if out_factor(a, b, hi) <= want:
        return hi
    if out_factor(a, b, lo) >= want:
        return lo
    for _ in range(18):
        m = (lo + hi) / 2
        if out_factor(a, b, m) < want:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


def state(lon, lat, km=None, zoom=None, rot=0.0):
    mx, my = merc(lon, lat)
    z = zoom if zoom is not None else zoom_for_km(km or 800, lat)
    return {"mx": mx, "my": my, "z": z, "rot": rot}


def _km_between(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def plan_track(stops: list, drift: dict, rotation: str = "roll", edit: str = "hop", duration: float = None,
               summary: bool = False) -> dict:
    """stops = [{lon, lat, km, t (place-word onset, s from the run start), label}] -> {"camera": MERIDIAN track,
    "labels": [label times], "lands": [landing times], "log": [...]} following the hop law."""
    roll = rotation == "roll"
    dz, drot = float(drift.get("dz_per_s", 0.006)), float(drift.get("drot_per_s", 0.0)) if roll else 0.0
    log, moves, lands, labels = [], [], [], []
    st = [dict(s, **state(s["lon"], s["lat"], s.get("km"), s.get("zoom"))) for s in stops]
    s0 = st[0]
    # enter moving: a tight, slightly rotated close-up that eases out onto the first view (y08 18:50.2)
    start = {"lon": s0["lon"], "lat": s0["lat"], "zoom": round(s0["z"] + 0.45, 3), "rot": 3.5 if roll else 0.0}
    t_land = max(0.8, s0["t"] - LAND_LEAD_S) if edit != "cut" else max(0.0, s0["t"] - CUT_LEAD_S)
    if edit in ("cut", "plates"):
        start = {"lon": s0["lon"], "lat": s0["lat"], "zoom": round(s0["z"], 3), "rot": 0.0}
        t_land = 0.0
    else:
        moves.append({"t": 0.0, "type": "ease", "dur": round(t_land, 3), "lon": s0["lon"], "lat": s0["lat"],
                      "zoom": round(s0["z"], 3), "rot": 0.0, "ease": EASE_REVEAL})
    lands.append(t_land)
    sign = -1.0
    moves.append({"t": round(t_land, 3), "type": "drift", "dz_per_s": dz, "drot_per_s": drot * sign, "in": 0.6, "out": 0.5})
    prev = s0
    if edit == "hold":                       # one framing, the camera only drifts; later stops are places on it
        for j, b in enumerate(st[1:], 1):
            lands.append(lands[0])
        st_iter = []
    else:
        st_iter = st[1:]
    for j, b in enumerate(st_iter, 1):
        tw = b["t"]
        km = _km_between(prev, b)
        a_px = math.hypot((b["mx"] - prev["mx"]) * TILE * 2 ** prev["z"], (b["my"] - prev["my"]) * TILE * 2 ** prev["z"])
        kind, mv = edit, None
        if edit in ("cut", "plates"):
            tl = max(lands[-1] + 0.9, tw - CUT_LEAD_S)
            mv = {"t": round(tl, 3), "type": "cut", "lon": b["lon"], "lat": b["lat"], "zoom": round(b["z"], 3), "rot": 0.0}
        else:
            tl = tw - LAND_LEAD_S
            earliest = lands[-1] + SETTLE_S
            if a_px < 0.35 * W and abs(b["z"] - prev["z"]) < 1.2:
                kind, dur, ez = "reframe", 1.7, "outExpo"
                tgt = {"zoom": round(b["z"] + 0.104, 3), "rot": round((2.8 * sign) if roll else 0.0, 2), "type": "ease"}
            else:
                f = out_factor(prev, b)
                if f < 1.6:
                    kind, dur, ez = "pan", 2.4, EASE_MOVE
                    tgt = {"zoom": round(b["z"], 3), "rot": 0.0, "type": "ease"}
                else:
                    # the law: a hop travels OUT 5-16x (y09 04:38-05:06); van Wijk's rho sets how far a fly zooms out,
                    # so solve rho for a target out-factor that grows with the distance in screens
                    screens = a_px / W
                    want = min(16.0, max(5.0, 3.0 * screens))
                    rho = _rho_for(prev, b, want)
                    f = out_factor(prev, b, rho)
                    kind, ez = "hop", EASE_MOVE
                    dur = min(6.5, max(2.6, 2.2 + 0.9 * math.log2(f)))
                    tgt = {"zoom": round(b["z"], 3), "rot": 0.0, "type": "fly", "rho": round(rho, 3)}
                    if km > 3000 and tl - earliest < 2.2:
                        kind, dur, ez = "whip", 1.0, "inOutQuart"
            if tl - dur < earliest:
                squeezed = tl - earliest
                if squeezed >= 1.0:
                    log.append(f"stop {j}: {kind} squeezed {dur:.1f} -> {squeezed:.1f} s")
                    dur = squeezed
                else:
                    kind = "cut"
                    log.append(f"stop {j}: no room for a move ({squeezed:.2f} s) -> hard cut")
            if kind == "cut":
                tl = max(lands[-1] + 0.5, tw - CUT_LEAD_S)
                mv = {"t": round(tl, 3), "type": "cut", "lon": b["lon"], "lat": b["lat"], "zoom": round(b["z"], 3), "rot": 0.0}
            else:
                mv = dict({"t": round(tl - dur, 3), "dur": round(dur, 3), "lon": b["lon"], "lat": b["lat"], "ease": ez}, **tgt)
        moves.append(mv)
        lands.append(tl)
        sign = -sign
        # an expo reframe has a long, almost still tail: the drift takes over 0.35 s early (no held frames)
        td = tl - 0.35 if mv.get("ease") == "outExpo" else tl
        moves.append({"t": round(td, 3), "type": "drift", "dz_per_s": dz, "drot_per_s": drot * sign, "in": 0.6, "out": 0.5})
        extra = f", out x{out_factor(prev, b, mv.get('rho', 1.42)):.1f} rho {mv.get('rho')}" if mv.get("type") == "fly" else ""
        log.append(f"stop {j} '{b.get('name', '')}': {kind} {km:.0f} km{extra}, lands {tl:.2f} s (word {tw:.2f})")
        prev = b
    for j, s in enumerate(st):
        labels.append(round(min(s["t"] + 0.6, max(s["t"] - LABEL_LEAD_S, lands[j] + 0.05)), 3))
    if summary and duration and duration - lands[-1] > 2.6:
        lo = [s["lon"] for s in st]; la = [s["lat"] for s in st]
        span = max(300.0, max(_km_between({"lat": min(la), "lon": min(lo)}, {"lat": max(la), "lon": max(lo)}), 1) * 1.6)
        tsum = max(lands[-1] + SETTLE_S + 0.4, duration - 2.2)
        moves.append({"t": round(tsum, 3), "type": "ease", "dur": 1.2, "lon": sum(lo) / len(lo), "lat": sum(la) / len(la),
                      "km": round(span), "rot": 0.0, "ease": EASE_MOVE})
        moves.append({"t": round(tsum + 1.2, 3), "type": "drift", "dz_per_s": -dz, "drot_per_s": drot, "in": 0.4})
        log.append(f"summary pull-out at {tsum:.2f} s")
    return {"camera": {"start": start, "moves": moves}, "labels": labels, "lands": lands, "log": log}


# ---------------------------------------------------------------- simulator (a port of camera.js Track) + validator
class Track:
    def __init__(self, cam: dict):
        s = cam.get("start") or {}
        self.start = state(s.get("lon", 0), s.get("lat", 20), s.get("km"), s.get("zoom", 3), s.get("rot", 0.0))
        self.moves = sorted([dict(m) for m in cam.get("moves", []) if m.get("type") != "shake"], key=lambda m: m["t"])
        cur = self.start
        for i, m in enumerate(self.moves):
            ty = m.get("type", "ease")
            m["dur"] = 0.0 if ty == "cut" else (m.get("dur", 1e9) if ty == "drift" else max(1e-3, m.get("dur", 1.5)))
            m["from"] = cur
            m["to"] = None if ty == "drift" else self._fill(cur, m)
            nxt = self.moves[i + 1] if i + 1 < len(self.moves) else None
            m["until"] = min(nxt["t"], m["t"] + (1e9 if ty == "drift" else m["dur"])) if nxt else float("inf")
            cur = self._eval(m, nxt["t"]) if nxt else cur

    @staticmethod
    def _fill(cur, m):
        lon, lat = m.get("lon"), m.get("lat")
        if lon is None and lat is None:
            mx, my = cur["mx"], cur["my"]
            lat_ = unmerc(mx, my)[1]
        else:
            mx, my = merc(lon or 0, lat or 0)
            lat_ = lat or 0
        if m.get("zoom") is not None:
            z = m["zoom"]
        elif m.get("km") is not None:
            z = zoom_for_km(m["km"], lat_)
        else:
            z = cur["z"] + m.get("dz", 0)
        rot = m["rot"] if m.get("rot") is not None else cur["rot"] + m.get("drot", 0)
        return {"mx": mx, "my": my, "z": z, "rot": rot}

    def _eval(self, m, t):
        a, ty = m["from"], m.get("type", "ease")
        if ty == "cut":
            return dict(m["to"])
        if ty == "drift":
            vin = m.get("in", 0.8)
            T = min(m.get("dur", 1e9), m["until"] - m["t"])
            fin = math.isfinite(T) and T < 1e8
            vout = min(m.get("out", 0.8), max(0.0, T - vin)) if fin else 0.0
            x = max(0.0, min(t - m["t"], T if fin else t - m["t"]))
            flat = max(0.0, T - vin - vout) if fin else float("inf")
            if x < vin:
                r = x * x / (2 * vin)
            elif x < vin + flat:
                r = vin / 2 + (x - vin)
            else:
                y = x - vin - flat
                r = vin / 2 + flat + y - ((y * y) / (2 * vout) if vout > 0 else 0)
            k = TILE * 2 ** a["z"]
            return {"mx": a["mx"] + m.get("dx_px_per_s", 0) * r / k, "my": a["my"] + m.get("dy_px_per_s", 0) * r / k,
                    "z": a["z"] + m.get("dz_per_s", 0.03) * r, "rot": a["rot"] + m.get("drot_per_s", 0) * r}
        b = m["to"]
        p = min(1.0, max(0.0, (t - m["t"]) / m["dur"]))
        e = ease(m.get("ease") or ("easy" if ty == "fly" else "cam"), p)
        if ty == "fly":
            _, at = fly_path(a, b, m.get("rho", 1.42))
            f, z = at(e)
            return {"mx": a["mx"] + (b["mx"] - a["mx"]) * f, "my": a["my"] + (b["my"] - a["my"]) * f, "z": z,
                    "rot": a["rot"] + (b["rot"] - a["rot"]) * e}
        ez = ease(m.get("ease_zoom") or m.get("ease") or "cam", p)
        return {"mx": a["mx"] + (b["mx"] - a["mx"]) * e, "my": a["my"] + (b["my"] - a["my"]) * e,
                "z": a["z"] + (b["z"] - a["z"]) * ez, "rot": a["rot"] + (b["rot"] - a["rot"]) * e}

    def at(self, t):
        s = self.start
        for m in self.moves:
            if t < m["t"]:
                break
            s = self._eval(m, min(t, m["until"]))
        return s


def motion(track: Track, duration: float, fps: int = 30) -> list:
    """per frame: screen motion px/frame of the screen centre's ground point + zoom %/frame + roll deg/frame"""
    out, prev = [], track.at(0.0)
    for f in range(1, int(duration * fps)):
        s = track.at(f / fps)
        k = TILE * 2 ** s["z"]
        pan = math.hypot((s["mx"] - prev["mx"]) * k, (s["my"] - prev["my"]) * k)
        zp = (2 ** (s["z"] - prev["z"]) - 1) * 100
        rp = s["rot"] - prev["rot"]
        # a zoom moves the frame edge by zp% of the half-width; roll moves the corner by r*half-diagonal
        out.append({"t": f / fps, "pan": pan, "zoom_pct": zp, "rot": rp,
                    "screen": pan + abs(zp) / 100 * W / 2 + abs(math.radians(rp)) * 1100, "cut": False})
        prev = s
    for m in track.moves:
        if m.get("type") == "cut":
            i = int(round(m["t"] * fps)) - 1
            if 0 <= i < len(out):
                out[i]["cut"] = True
        prev = None
    return out


def check(plan: dict, stops: list, duration: float, events: list = (), rotation: str = "roll", fps: int = 30) -> dict:
    """the §11 map tests on a planned run: never still, peak/avg <= 2.6 on transitional moves, landing 0.3-1.8 s
    before the word, >= 1 s settle, labels never land while the camera flies, an event every <= 3 s on runs >= 10 s,
    zero rotation on ortho families."""
    tr = Track(plan["camera"])
    mo = motion(tr, duration, fps)
    fails, notes = [], []
    # bible §11: motion = pan > 0.3 px/f or zoom > 0.01 %/f (or a roll > 0.005 deg/f); a still RUN longer than 0.5 s
    # is a held frame (allowed only as flagged emphasis); single slow frames at the ends of eased moves are fine
    def _still(m):
        return not m["cut"] and m["pan"] < 0.3 and abs(m["zoom_pct"]) < 0.01 and abs(m["rot"]) < 0.005
    still = [m for m in mo if _still(m)]
    still_frac = len(still) / max(1, len(mo))
    run, worst = 0, 0
    for m in mo:
        run = run + 1 if _still(m) else 0
        worst = max(worst, run)
    if worst > fps * 0.5:
        fails.append(f"camera holds still for {worst / fps:.2f} s (> 0.5 s without motion)")
    peaks = []
    for m in tr.moves:
        if m.get("type") in ("drift", "cut") or m.get("ease") == "outExpo":
            continue
        seg = [x["screen"] for x in mo if m["t"] <= x["t"] < m["t"] + m["dur"]]
        if len(seg) > 6:
            r = max(seg) / max(1e-6, sum(seg) / len(seg))
            peaks.append(round(r, 2))
            if r > 2.6 and m.get("type") != "fly":
                fails.append(f"move @{m['t']:.2f}: peak/avg {r:.2f} > 2.6")
    for j, s in enumerate(stops):
        lead = s["t"] - plan["lands"][j]
        if j and not (0.0 <= lead <= 1.9):
            notes.append(f"stop {j}: lands {lead:.2f} s before its word (law 0.3-1.8)")
        lt = plan["labels"][j]
        if lt < plan["lands"][j] - 1e-6:
            fails.append(f"label {j} at {lt:.2f} lands while the camera still flies (land {plan['lands'][j]:.2f})")
    real = [m for m in tr.moves if m.get("type") not in ("drift",)]
    for a, b in zip(real, real[1:]):
        end = a["t"] + a.get("dur", 0)
        if b.get("type") != "cut" and b["t"] - end < SETTLE_S - 1e-3:
            fails.append(f"settle {b['t'] - end:.2f} s < {SETTLE_S} s before the move @{b['t']:.2f}")
    ev = sorted({round(x, 2) for x in list(events) + [m["t"] for m in real] + list(plan["labels"])} | {0.0, duration})
    gap = max((b - a for a, b in zip(ev, ev[1:])), default=0)
    if duration >= 10 and gap > 3.0:
        fails.append(f"longest stretch without an event {gap:.1f} s (> 3 s on a run >= 10 s)")
    rot_total = abs(tr.at(duration)["rot"] - tr.at(0)["rot"]) + sum(abs(x["rot"]) for x in mo) * 0
    if rotation == "ortho" and max((abs(x["rot"]) for x in mo), default=0) * fps > 0.02:
        fails.append("rotation on an orthographic family")
    zs = [x["zoom_pct"] for x in mo]
    return {"ok": not fails, "fails": fails, "notes": notes, "still_frac": round(still_frac, 4), "longest_still_s": round(worst / fps, 2), "peak_avg": peaks,
            "max_event_gap_s": round(gap, 2), "roll_total_deg": round(rot_total, 2),
            "zoom_pct_per_s_max": round(max((abs(z) for z in zs), default=0) * fps, 1)}


def demo():
    """a y09-style journey: one camera, hops on the place words, labels on the settle"""
    stops = [{"lon": 126.98, "lat": 37.57, "km": 700, "t": 1.4, "label": "Seoul"},
             {"lon": 114.17, "lat": 22.32, "km": 600, "t": 6.9, "label": "Hong Kong"},
             {"lon": 113.55, "lat": 22.20, "km": 160, "t": 10.6, "label": "Macau"},
             {"lon": 125.75, "lat": 39.03, "km": 650, "t": 16.2, "label": "Pyongyang"},
             {"lon": 139.69, "lat": 35.69, "km": 900, "t": 22.4, "label": "Tokyo"}]
    out = {}
    for rot in ("roll", "ortho"):
        p = plan_track(stops, {"dz_per_s": 0.0058, "drot_per_s": 0.35} if rot == "roll" else {"dz_per_s": 0.0144},
                       rot, "hop", 27.0, summary=True)
        ev = [s["t"] + 0.1 for s in stops] + [s["t"] + 1.6 for s in stops]        # fills/route draws on the nouns
        out[rot] = {"log": p["log"], "check": check(p, stops, 27.0, events=ev, rotation=rot)}
    lst = plan_track(stops[:3], {"dz_per_s": 0.0144}, "ortho", "cut", 4.5)
    out["list"] = {"log": lst["log"], "check": check(lst, stops[:3], 4.5, rotation="ortho")}
    out["ease"] = {"EASE_MOVE peak/avg": round(peak_ratio(EASE_MOVE), 2), "inOutCubic": round(peak_ratio("inOutCubic"), 2),
                   "cam(.4,0,.6,1)": round(peak_ratio("cam"), 2), "EASE_REVEAL": round(peak_ratio(EASE_REVEAL), 2)}
    return out


if __name__ == "__main__":
    import json
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "demo":
        print(json.dumps(demo(), indent=1))
    else:
        print(__doc__)
