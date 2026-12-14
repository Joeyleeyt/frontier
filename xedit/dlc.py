#!/usr/bin/env python3
"""xedit/dlc.py — XEDIT as a scene DLC: XCOMP compositions cut into a normal Frontier video (moments.py's pattern).

    enabled(look)                    look.v6.xedit is on ({"share": 0.35, "family": "auto"|"cobra"|"gambit"|"ember"|
                                     "intel", "palette": {...} from autostyle v4 / a list of skill ids})
    plan(job, look, engine, blocked) -> job/xedit/plan.json (palette, compositions with resolved assets, problems)
    render(job, force)               -> [(start, path, dur)]: job/motion/xedit_NN_<beat>.mp4 (+ .sfx.json in the
                                     engine's [[at, sound, db]] form, + job/sound_marks.json entries src "xedit")
    add_to_timeline(segs, srt, job, style, force, workers=1, engine=None)   make_video._with_scene_dlcs' door

    python3 -m xedit.dlc plan   JOB [--family cobra] [--share 0.35] [--max N] [--title "..."]
    python3 -m xedit.dlc render JOB [--force]
    python3 -m xedit.dlc stills JOB OUT.jpg            (4 frames of every composition, one browser at a time)

The compositions take their seconds from plain footage and from the regular graphics (doc_/kit_); scenes another DLC
placed on its words (maps, real pages, photo scenes, moments, 3D, cards — PROTECTED) are never covered: the director
is told those seconds and anything that still lands on one is left out. Chromium: one browser at a time, inside the
machine's GPU lock (~/pharos3d/gpulock.py) unless this process or a parent already holds it. Any failure inside is
logged and the video goes on without compositions.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
if str(FRONTIER) not in sys.path:
    sys.path.insert(0, str(FRONTIER))

from xedit import palette as P          # noqa: E402

VERSION = "xedit-dlc-1"
# scenes another DLC put on its words: never covered (moments.py's list + the later DLCs' own prefixes)
PROTECTED = ("introcap", "map_", "headline_", "strip_", "tilt_", "press_", "spot_", "objects_", "moment_", "match_",
             "textcut_", "vox_", "threed_", "opening", "arch_", "chapter_", "title_", "quest_", "terra_", "surge_",
             "xedit_")
REGULAR = ("doc_", "kit_", "scene_")     # plain graphics that give way to a composition
STRUCTURAL = {"hit", "sub_drop", "stamp_thud", "reverse_swell", "riser", "rumble", "whip", "ping"}
SFX_MAP = {
    "swoosh": "whoosh", "whoosh": "whoosh", "fast_whoosh": "whoosh", "rising_whoosh": "whoosh", "whoosh_up": "whoosh",
    "whoosh_deep": "whoosh", "shimmer_whoosh": "whoosh", "reverse_whoosh": "reverse_swell", "paper_whoosh": "paper",
    "paper_slap": "paper", "paper_tear": "paper", "low_hit": "hit", "soft_impact": "hit", "impact": "hit",
    "punch": "hit", "clack": "hit", "slam": "hit", "cell_door_slam": "stamp_thud", "stamp": "stamp_thud",
    "digital_blips": "blip8", "soft_ticks": "clock_tick", "tick": "clock_tick", "low_boom_tail": "sub_drop",
    "boom": "sub_drop", "big_boom": "sub_drop", "sub_boom": "sub_drop", "low_drone_swell": "reverse_swell",
    "drone": "rumble", "ink_swell": "reverse_swell", "hiss_swell": "reverse_swell", "riser": "riser",
    "rumble": "rumble", "shimmer": "ping", "typewriter": "typekey", "shutter": "shutter", "marker": "scribble",
    "pop": "pop", "tv_hum": "hum", "heartbeat": "heartbeat", "wind_ambience": None,
    "glitch": "glitch", "light_flare": "flash", "neon_zap": "glitch",           # ROSTER (r13): neon arrows / lightning, red eyes
}


def enabled(look: dict) -> bool:
    return bool(P.cfg_of(look or {}))


def _root(job: Path) -> Path:
    d = Path(job) / "xedit"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _title(job: Path) -> str:
    for n in ("title.txt",):
        f = Path(job) / n
        if f.exists():
            t = f.read_text(encoding="utf-8").strip().splitlines()
            if t and t[0].strip():
                return t[0].strip()
    return Path(job).name.replace("-", " ")


# ── the machine lock (one Chromium render at a time on this Mac) ──────────────────────────────────────────────────
def _lock_held_by_us(lock_py: Path) -> bool:
    try:
        holder = (lock_py.parent / ".gpu.lock").read_text(encoding="utf-8")
        m = re.search(r"pid (\d+)", holder)
        if not m:
            return False
        want, pid = int(m.group(1)), os.getpid()
        for _ in range(8):
            if pid == want:
                return True
            pid = int(subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True,
                                     timeout=10).stdout.strip() or 0)
            if pid <= 1:
                return False
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return False


def machine_lock(name: str):
    """~/pharos3d/gpulock.py's lock, unless this process / a parent holds it (or says so: FRONTIER_GPU_LOCK_HELD=1,
    JFK_GPU_LOCK_HELD=1, XEDIT_GPU_LOCK_HELD=1) — a nested take would wait on itself."""
    cand = Path(os.environ.get("FRONTIER_GPU_LOCK") or (Path.home() / "pharos3d" / "gpulock.py"))
    if any(os.environ.get(k) == "1" for k in ("FRONTIER_GPU_LOCK_HELD", "JFK_GPU_LOCK_HELD", "XEDIT_GPU_LOCK_HELD")) \
            or not cand.is_file() or _lock_held_by_us(cand):
        return contextlib.nullcontext()
    try:
        mod = sys.modules.get("gpulock")
        if mod is None or not hasattr(mod, "gpu_lock"):
            import importlib.util
            spec = importlib.util.spec_from_file_location("gpulock", str(cand))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        return mod.gpu_lock(name)
    except Exception:                                            # noqa: BLE001 - a broken lock never stops a video
        return contextlib.nullcontext()


def _wait_machine(log, min_level: int = 30, min_free_gb: float = 10.0, max_wait_s: int = 1200, stop=None) -> None:
    """builder_common: memory level >= 30 and >= 10 GB free before a render (waits up to 20 min, then goes on).
    stop (f1_stage3, the bank drawing ahead): a callable — True ends the wait."""
    import shutil
    t0, said = time.time(), 0.0
    while time.time() - t0 < max_wait_s:
        if stop is not None and stop():
            return
        try:
            lvl = int(subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True,
                                     timeout=10).stdout.strip() or 100)
        except (OSError, ValueError, subprocess.SubprocessError):
            lvl = 100
        free = shutil.disk_usage("/").free / 1e9
        if lvl >= min_level and free >= min_free_gb:
            return
        if time.time() - said > 120:
            log(f"  xedit: waiting for the machine (memory level {lvl}, {free:.1f} GB free)")
            said = time.time()
        time.sleep(15)


# ── plan ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def plan(job, look: dict = None, engine=None, blocked: list = None, log=print, max_n: int = 0, title: str = "") -> dict:
    """The job's compositions (job/xedit/plan.json)."""
    from xedit import director as D
    job = Path(job)
    look = look or {}
    cfg = P.cfg_of(look) or dict(P.DEFAULT_CFG)
    title = title or _title(job)
    script = ""
    try:
        import moments
        script = moments._script(job)
    except Exception:                                            # noqa: BLE001
        pass
    style = ""
    try:
        style = (job / "style.txt").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    pal = P.for_look(look, title, text=script[:3000], channel=style or "documentary")
    from xedit import brand as B                                   # ONE identity: the look's brand, else the family's
    pal["brand"] = B.of_look(look) or B.build(pal.get("family") or "cobra", pal)
    pal["_text"] = f"{title} {script[:4000]}"                    # what the film is about (template menus: map kits)
    # EDITQ 10-21: the style's identity — its library families (mix) lead the menu, its look groups and intro reach the
    # film's bible (look.v6.xedit = {family, mix, look, look2, intro, ...}, styles/*.json)
    if cfg.get("mix") and not pal.get("mix"):
        pal["mix"] = [m for m in cfg["mix"] if m != pal.get("family")]
    pal["_cfg"] = {k: cfg[k] for k in ("mix", "look", "look2", "reference") if cfg.get(k)}
    pal["_intro"] = str(cfg.get("intro", "pages")).lower()
    share = max(0.05, min(1.0, float(cfg.get("share") or 0.35)))
    max_n = int(max_n or cfg.get("max") or 0)
    # R11 MODERN (Robin 10-16: "ty MrBeast type animace, ty moderní 3D, používej u takových topics — moderní, trending,
    # youtubeři, streameři, celebrity, značky — a na tyhle niches dělej research pro ty tweety"): a modern topic is
    # cut in PAGES (real pages / posts on tilted planes) + META (phones, web cards, neon sums) — they lead the menu —
    # and its real posts / YouTube pages / articles are captured before the director plans
    modern = False
    try:
        from xedit import social_pages as SP
        modern = bool(SP.modern_topic(title, script, pal.get("analysis") or {}))
    except Exception:                                            # noqa: BLE001 - not modern then
        SP = None
    if modern:
        lead = [f for f in ("pages", "meta") if f != pal.get("family")]
        pal["mix"] = lead + [m for m in pal.get("mix") or [] if m not in lead]
        pal["modern"] = True
        log("xedit: a modern topic — PAGES + META lead the menu (real posts, pages, phones), real posts researched")
    inv = inventory(engine, job, look, pal, log)
    if modern and SP is not None:
        try:
            inv["documents"] = list(SP.research(engine, job, title, script, people=list(inv.get("people") or {}),
                                                log=log) or [])
            log(f"xedit: {len(inv['documents'])} real page(s) / post(s) captured for the director")
        except Exception as e:                                   # noqa: BLE001 - the photos then
            log(f"xedit: real posts research skipped — {type(e).__name__}: {str(e)[:160]}")
    intro = []
    mode = str(cfg.get("intro", "pages")).lower()
    from xedit import variety as V                               # Robin 10-22: no two videos of a channel look the
    channel = V.channel_of(job)                                  # same — the last videos' cold opens and devices
    pal["_recent"] = [r for r in V.recent(channel, 5) if r.get("title") != title][:4]
    if modern and mode in ("pages", "dossier"):                  # a modern film opens on its real pages / posts
        try:
            from xedit import pages_intro
            intro = pages_intro.build(engine, job, title, log)
        except Exception as e:                                   # noqa: BLE001 - the DOSSIER cold open then
            log(f"xedit pages intro: skipped — {type(e).__name__}: {str(e)[:160]}")
            intro = []
    if not intro and mode in ("pages", "dossier"):               # R10 (Robin 10-16 "intro musí být nejlepší … jako
        try:                                                     # ten dossier"): the DOSSIER cold open first — the
            from xedit import dossier_open                       # r05 replica on the film's own real pictures and words
            from xedit import assets as _A
            with _A.cold_open():                                 # d3: its people past 60 % too (XEDIT_CEILING)
                intro = dossier_open.build(engine, job, title, pal, look, log,
                                           avoid=V.openers_before(channel, title))
        except Exception as e:                                   # noqa: BLE001 - PAGES then
            log(f"xedit dossier cold open: skipped — {type(e).__name__}: {str(e)[:160]}")
            intro = []
    if not intro and mode == "pages":                            # Robin 10-15: the PAGES cold open on real pages —
        try:                                                     # the only second look a film may carry, only here
            from xedit import pages_intro
            intro = pages_intro.build(engine, job, title, log)
        except Exception as e:                                   # noqa: BLE001 - the director plans the opening then
            log(f"xedit pages intro: skipped — {type(e).__name__}: {str(e)[:160]}")
            intro = []
    blocked2 = list(blocked or []) + [(float(c["t0"]), float(c["t1"]), "the cold open") for c in intro]
    if not intro:                     # no cold open was built: the bible keeps the hook moment for the director (10-23:
        pal["_intro"] = "none"        # with "pages" left here the bible dropped it and the film opened on nothing)
    bible = D.film_bible(job, pal, look, inv, log) if hasattr(D, "film_bible") else {}
    if bible:
        pal["_bible_menu"] = list(bible.get("menu") or [])
    res = D.direct(engine, job, pal, look, blocked2, share, title, log, max_n=max_n, inventory=inv)
    V.remember(channel, title, opener=str((intro[0].get("opener") or intro[0].get("template") or "") if intro else ""),
               grammar={b: lst[0] for b, lst in (bible.get("grammar") or {}).items() if lst},
               motif=str((bible.get("motif") or {}).get("template") or ""),
               bookend=str((bible.get("bookend") or {}).get("template") or ""))
    if intro:
        res["compositions"] = intro + list(res.get("compositions") or [])
        for k, c in enumerate(res["compositions"]):
            c["k"] = k
    res["inventory"] = inv
    out = {"version": VERSION, "title": title, "made": time.strftime("%Y-%m-%d %H:%M:%S"), "cfg": {k: v for k, v in
           cfg.items() if k != "palette"}, "palette": pal, "share": share, "blocked": blocked or [], **res}
    try:
        from xedit import assets as A
        out["spend"] = A.ledger(job)
        out["credits"] = A.credits(job)
    except Exception:                                            # noqa: BLE001
        pass
    (_root(job) / "plan.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


def early_head(job, look: dict, engine, log=print) -> dict:
    """XEDIT_EARLY_AT=footage (night plan 10-23): what XEDIT can do at stage 2 while the footage is still being cut —
    the named people's verified photos and clean cut-outs (inventory(); cached in xedit/assets, so the plan's own
    inventory is instant later). Nothing that needs footage frames: no director, no drawing, no cover, no clock.
    Concorde planned blind instead: 240 "the job has no footage yet", 0 compositions, $1.58 of director calls, and the
    re-plans closed for stage 3. Returns the inventory ({} when XEDIT is off)."""
    look = look or {}
    if not enabled(look):
        return {}
    job = Path(job)
    title = _title(job)
    script = ""
    try:
        import moments
        script = moments._script(job)
    except Exception:                                            # noqa: BLE001
        pass
    style = ""
    try:
        style = (job / "style.txt").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    pal = P.for_look(look, title, text=script[:3000], channel=style or "documentary")   # the family plan() picks
    inv = inventory(engine, job, look, pal, log)
    log("xedit: the footage is still being cut — the people's photos are sourced now, the compositions are planned "
        "once the footage is in (XEDIT_EARLY_AT=footage)")
    return inv


def _people_of(job: Path, look: dict) -> list:
    """The people the narration names, most-mentioned first (the footage plan's per-stretch person, the AI look's
    analysis) — at most 4."""
    from collections import Counter
    cnt = Counter()
    try:
        for n in json.loads((Path(job) / "youtube" / "needs.json").read_text(encoding="utf-8")):
            if isinstance(n, dict) and str(n.get("person") or "").strip():
                cnt[str(n["person"]).strip()] += 1
    except (OSError, ValueError):
        pass
    try:
        an = (((json.loads((Path(job) / "auto_style.json").read_text(encoding="utf-8")).get("auto") or {})
               .get("analysis")) or {})
        for p in an.get("people") or []:
            cnt[str(p).strip()] += 0.5
    except (OSError, ValueError, AttributeError):
        pass
    from xedit import director as D
    try:
        spoken = D.spoken_set(D.timed(job)[3])
    except Exception:                                            # noqa: BLE001
        spoken = set()
    return [n for n, _ in cnt.most_common(8) if n and not D.unspoken(n, spoken)][:4]


def inventory(engine, job: Path, look: dict, pal: dict, log) -> dict:
    """What the job can really show, sourced BEFORE the director plans (asset-aware template choice): per named
    person a verified real photo and whether a CLEAN cut-out exists (assets.cut_quality)."""
    from xedit import assets as A
    out = {"people": {}, "documents": []}
    fam = pal.get("family") or "cobra"

    def one(name):                               # 10-22 (Robin "hlavní je rychlost"): the named people side by side
        return name, A.resolve(engine, job, {"kind": "person", "name": name, "query": name}, fam, look, log=log)

    names = _people_of(Path(job), look)
    for name, rec in _side_by_side(one, names) if len(names) > 1 else [one(n) for n in names]:
        if rec:
            out["people"][name] = {"photo": True, "cutout": True}
            continue
        err = str((A._db(job).get(A._key({"kind": "person", "name": name}, fam)) or {}).get("error") or "")
        out["people"][name] = {"photo": "no clean cut-out" in err, "cutout": False,
                               "why": re.sub(r"^\w+Error: ", "", err)[:90]}
    log("xedit inventory: " + ("; ".join(f"{n} photo {'yes' if r['photo'] else 'no'} / cut-out "
                                          f"{'yes' if r['cutout'] else 'no'}" for n, r in out["people"].items())
                               or "no named people"))
    return out


# ── render ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _pack_stamp(packs: list) -> str:
    h = hashlib.sha1()
    for p in ["core"] + list(packs or []):
        f = HERE / "js" / (f"skills_{p}.js" if p != "core" else "core.js")
        if f.exists():
            h.update(f"{f.name}:{f.stat().st_mtime_ns}".encode())
    return h.hexdigest()[:12]


def frontier_cues(xsfx: list, dur: float) -> list:
    """XCOMP's cues -> the engine's [[at, sound, db]] (sfx.BANK names), thinned to one cue per 0.25 s."""
    out, last = [], -9.0
    for c in sorted(xsfx or [], key=lambda c: float(c.get("t") or 0)):
        name = SFX_MAP.get(str(c.get("sound") or ""), "whoosh" if "whoosh" in str(c.get("sound")) else None)
        at = float(c.get("t") or 0)
        if not name or at > dur - 0.05 or at - last < 0.25:
            continue
        db = max(-22.0, min(-4.0, float(c.get("db") or -14) + 6.0))
        out.append([round(at, 3), name, round(db, 1)])
        last = at
    return out


SOFT = ("whoosh", "whoosh_out", "reverse_swell", "riser", "rumble", "hum")
SHARP = ("hit", "pop", "ping", "click", "tap", "scribble", "paper", "shutter", "stamp_thud", "typekey", "clock_tick",
         "blip8", "sub_drop", "glitch", "flash", "tape")


# R6's levels (TRAILER / SCORE, and the fallback when soundplan cannot be read): see soundplan.XEDIT
R6_POLICY = {"meter": "rms50", "cue_db": None, "soft_db": None, "entry_db": -8.0, "label_db": -12.0, "intro_db": None,
             "floor": -6.0, "click": True, "entry": "always", "calm_entry": "always"}


def cue_policy(look: dict = None) -> dict:
    """The film's register's XEDIT cue policy (soundplan.XEDIT: the register the sound plan will use, look.v6.sound /
    look.sound, default essay)."""
    try:
        import soundplan
        return soundplan.xedit_policy(soundplan.look_sound(look or {}).get("register") or "essay")
    except Exception:                                            # noqa: BLE001 - R6 as before
        return dict(R6_POLICY)


def audible(cues: list, policy: dict = None) -> list:
    """The register's levels on [[at, sound, db(, role)]] (soundplan.XEDIT). TRAILER / SCORE = R6 (Cuba v5: 7 of 13
    composition cues had no audible onset under the voice and the bed): every cue at -6 dB or louder, and a soft one
    (a whoosh swells in, a reverse swell ends on its mark) gets a sharp companion on the same frame — a click —
    unless a sharp cue already lands within 0.12 s. ESSAY (Robin 10-22, Concorde 2:01 THE DROOP NOSE: "far too loud,
    doesn't fit at all"): no floor and no click; every cue capped under the voice (cue_db, soft_db)."""
    P = policy or R6_POLICY
    floor, out = P.get("floor"), []
    for a, n, d, *rest in cues:
        d = float(d) if floor is None else max(float(d), float(floor))
        cap = P.get("soft_db") if n in SOFT else P.get("cue_db")
        out.append([a, n, d if cap is None else min(d, float(cap))] + rest)
    if P.get("click", True):
        for a, n, d, *rest in list(out):
            if n in SOFT and n != "reverse_swell" and not any(abs(c[0] - a) <= 0.12 and c[1] in SHARP for c in out):
                out.append([a, "click", -6.0] + (["click"] if rest else []))
                # (a synthesised "pop" is a low thump: 3 % of it above 1.5 kHz — under the voice it never reads as a
                #  cut; a click is 82 %)
    return sorted(out, key=lambda c: (c[0], c[1]))


def comp_cues(spec: dict, head: float, dur: float, tail: float, policy: dict = None) -> tuple:
    """([[at, sound, db, role]], calm) of one drawn composition on its trimmed clock (0 = its first frame on screen):
    its own cues (role "cue"), the swell on the cut into it when none of its own is there ("entry"), R6's clicks
    ("click"), at the register's levels. calm = nothing sharp of its own, only soft sounds or none (a quiet title
    card: a glowing title over a still plate)."""
    P = policy or R6_POLICY
    raw = spec_cues(spec)
    own = [[round(a - head, 3), n_, d_, "cue"] for a, n_, d_ in frontier_cues(raw, dur + head + tail)
           if head - 0.05 <= a <= head + dur]
    calm = not any(not c.get("soft") and (SFX_MAP.get(str(c.get("sound"))) or "whoosh") not in SOFT
                   for c in raw if head - 0.05 <= float(c.get("t") or 0) <= head + dur)
    cues = list(own)
    if not own or own[0][0] > 0.1:          # the cut into a composition has its swell (ESSAY: soundplan keeps it only
        cues.insert(0, [0.0, "whoosh", float(P.get("entry_db") or -8.0), "entry"])     # in a real voice pause)
    return audible(cues, P), calm


def cue_marks(c: dict, start: float, cues: list, calm: bool, policy: dict = None) -> list:
    """sound_marks.json rows (src xedit) of one composition placed at `start`."""
    P = policy or R6_POLICY
    boost = INTRO_SFX_BOOST if P.get("intro_db") is None else float(P["intro_db"])
    out = []
    for at, name, db, role in cues:
        # R6: the recorded kit's cues carry their sound late in the file (a whoosh peaks 1-3 s in, a pop 0.5 s):
        # aligned by their PEAK they land on the composition's event, not up to 2.9 s after it
        if start + at < INTRO_S:                                 # R10 (Robin 10-16 "v intru jsi nedal sound effects"):
            db = min(float(db) + boost, -1.0)                    # the cold open's effects over the rest
        out.append({"t": round(start + at, 3), "name": name, "db": round(float(db), 1),
                    "align": "end" if name in ("reverse_swell", "riser") else "peak",
                    "structural": True, "why": f"xedit {c['k']} {c.get('beat')}", "src": "xedit",
                    "role": role, "calm": bool(calm), "meter": P.get("meter") or "rms50"})
    return out


TITLE_SKILL = re.compile(r"title|headline|date|name_cascade|slam|cascade|kicker_big|big_text|statement", re.I)
TITLE_MIN = 130          # px of a 1080 frame: a title's capitals ~8 % of the frame height (Robin 10-15, R6)
_HEX = re.compile(r"^#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")


def _rgb(h: str) -> tuple:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def brand_skin(spec: dict, log=None) -> dict:
    """R6 ONE BRAND, in the spec itself (never a gate after the fact): every designed colour is one of the kit's
    (ink / accent / accent2 / ground, white, black, a neutral grey) — another is moved to the nearest kit colour; a
    glow is the ink (v5's amber glow read as orange); every font is the kit's — titles, dates and names the display
    face (v5's PAGES date was typed in Lora), the rest the text face; a title is at least TITLE_MIN px."""
    b = spec.get("brand") or spec.get("_brand") or {}
    if not isinstance(b, dict) or not b.get("ink"):
        return spec
    kit = [x for x in (b.get("ink"), b.get("accent"), b.get("accent2"), b.get("ground")) if isinstance(x, str) and _HEX.match(x)]
    kit_rgb = [_rgb(x) for x in kit] + [(255, 255, 255), (0, 0, 0)]
    kit_hex = kit + ["#FFFFFF", "#000000"]
    disp, text = b.get("display_font") or b.get("display"), b.get("text_font") or b.get("text")
    typed = b.get("typed") or "Courier Prime"
    changed = []

    def near(h: str, key: str) -> str:
        r, g, bl = _rgb(h)
        if max(r, g, bl) - min(r, g, bl) <= 12:                   # a neutral grey belongs to every kit
            return h
        if key.lower() in ("glow", "glow_color", "halo"):
            return b.get("ink") or h
        k = min(range(len(kit_rgb)), key=lambda i: sum((a - c) ** 2 for a, c in zip((r, g, bl), kit_rgb[i])))
        return kit_hex[k]

    def walk(o, skill: str = ""):
        if isinstance(o, dict):
            sk = str(o.get("skill") or skill)
            for k, v in list(o.items()):
                if isinstance(v, str) and _HEX.match(v) and re.search(r"colou?r|glow|fill|stroke|tint|ink|accent|"
                                                                      r"border|marker|halo|shadow|bg$", k, re.I):
                    nv = near(v, k)
                    if nv.lower() != v.lower():
                        o[k] = nv
                        changed.append(f"{sk}.{k} {v}->{nv}")
                elif k == "font" and isinstance(v, str) and disp and text and v not in (disp, text, typed):
                    nv = disp if TITLE_SKILL.search(sk) else text
                    o[k] = nv
                    changed.append(f"{sk}.font {v}->{nv}")
                elif isinstance(v, (dict, list)):
                    walk(v, sk)
            if TITLE_SKILL.search(sk) and isinstance(o.get("text"), str) and isinstance(o.get("size"), (int, float)) \
                    and o["size"] < TITLE_MIN:
                changed.append(f"{sk}.size {o['size']:.0f}->{TITLE_MIN}")
                o["size"] = TITLE_MIN
        elif isinstance(o, list):
            for x in o:
                walk(x, skill)

    walk(spec.get("timeline") or [])
    walk(spec.get("post") or {})
    if changed and log:
        log(f"    xedit brand: {len(changed)} change(s) to the kit — " + "; ".join(changed[:6]))
    spec["_brand_skin"] = changed
    return spec


def _only_spoken(c: dict, words: list, job: Path) -> list:
    """R6: on-screen words only from the narration, ENFORCED (v6c shipped "October 28" on Kennedy's first appearance —
    the director's own problem list had flagged it): a template text slot with a word the narration never says, or a
    date the narration does not say at these words, is emptied before the render. Returns what was emptied."""
    from xedit import director as D
    tpl = D_lib_templates(c).get(c.get("template")) or {} if c.get("template") else {}
    slots = c.get("slots") or {}
    if not tpl or not slots:
        return []
    try:
        script = (Path(job) / "script.txt").read_text(encoding="utf-8")
    except OSError:
        return []
    spoken = D.spoken_set(script)
    w0, w1 = int(c.get("w0") or 0), int(c.get("w1") or 0)
    gone = []
    for name, sdef in (tpl.get("slots") or {}).items():
        typ = str((sdef or {}).get("type"))
        v = slots.get(name)
        if typ in D.TEXT_SLOTS and isinstance(v, list):
            # R11 (Robin 10-16, 'Armáda…' 0:18: a Czech film's notes said "KCTV" + "every move" — the director had
            # translated "každý jeho pohyb"): a list slot (notes, facts, lines) is checked line by line; a line with
            # an unsaid word leaves, and the slot is emptied when fewer than its minimum stay
            keep = [x for x in v if not (isinstance(x, str) and D.unspoken(x, spoken))]
            if len(keep) != len(v):
                lost = [x for x in v if x not in keep]
                if len(keep) < int((sdef or {}).get("min") or 1):
                    slots[name] = ""
                    gone.append(f"{name} {lost!r}")
                else:
                    slots[name] = keep
            continue
        if typ not in D.TEXT_SLOTS or not isinstance(v, str) or not v.strip():
            continue
        bad = D.unspoken(v, spoken)
        if not bad and typ == "date":
            near = {str(t_).lower() for i in range(max(0, w0 - 14), min(len(words), w1 + 1))
                    for t_ in D.tokens(str(words[i]["w"]))}
            bad = [t_ for t_ in D.tokens(v) if t_ not in near and D.NUM_WORDS.get(t_, t_) not in near
                   and t_ not in D.STOP_OK]
        if bad:
            slots[name] = ""
            gone.append(f"{name} {v!r}")
    return gone


_STAMP_WORD = {"cs": "TAJNÉ", "sk": "TAJNÉ", "pl": "TAJNE", "de": "GEHEIM", "fr": "CONFIDENTIEL", "es": "CLASIFICADO",
               "it": "RISERVATO", "pt": "CONFIDENCIAL", "nl": "GEHEIM", "ru": "СЕКРЕТНО", "uk": "ТАЄМНО", "hu": "TITKOS",
               "ro": "SECRET", "sv": "HEMLIGT", "da": "HEMMELIGT", "no": "HEMMELIG", "fi": "SALAINEN", "tr": "GİZLİ"}


def _job_lang(job: Path) -> str:
    """The video's language code (job/language.json, langs.py), "en" without one."""
    try:
        return str(json.loads((Path(job) / "language.json").read_text(encoding="utf-8")).get("code") or "en")
    except (OSError, ValueError, AttributeError):
        return "en"


_TEXT_KEYS = ("text", "label", "title", "caption", "year", "name", "kicker", "tag", "hook", "words")
_LOCK_SLACK = 0.35                               # seconds a text may lead its word before anything moves
_LOCK_MOVE = 2.5                                 # the most a composition / a text is moved to meet its words


def _node_texts(n: dict) -> list:
    out = [str(n[k]) for k in _TEXT_KEYS if isinstance(n.get(k), str) and n.get(k).strip() and not
           str(n.get(k)).startswith(("hl", "#", "/"))]
    if isinstance(n.get("lines"), list):
        out += [str(x) for x in n["lines"] if isinstance(x, str) and x.strip()][:1]
    return out


def _spoken_at(text: str, toks: list, lo: int, hi: int):
    """The index of the first word of `text` said in toks[lo:hi] (folded; an inflection counts; a number by its value,
    "dva tisíce jedenáct" = 2011), else None."""
    from xedit import director as D
    want = [t for t in D.tokens(text) if t not in D.STOP_OK and len(t) >= 2]
    if not want:
        return None
    first = want[0]
    if first.isdigit():
        try:
            import moments
            line = " ".join(toks[lo:hi])
            for nm in moments.numbers(line):
                v = nm.get("v") if isinstance(nm, dict) else None
                if isinstance(v, (int, float)) and str(int(v)) == first:
                    return lo + int(nm.get("i0") or 0)
        except Exception:                                        # noqa: BLE001
            pass
        for i in range(lo, hi):
            if first in D.tokens(toks[i]):
                return i
        return None
    one = {first}
    import difflib
    for i in range(lo, hi):
        got = D.tokens(toks[i])
        if any(g == first or D._inflected(g, one) or D._inflected(first, set(got)) or
               (len(first) >= 4 and difflib.SequenceMatcher(None, first, g).ratio() >= 0.78)   # the recogniser's
               for g in got if len(g) >= 2):                                                    # "odcovy" = otcovy
            return i
    return None


def _word_lock(c: dict, spec: dict, words: list, job: Path, extend: bool = True) -> float:
    """R10: a template shows its texts at its own fixed moments (0.35 s, 1.8 s in; a label's words spread evenly) —
    not when the narrator says them ("u otcovy rakve" on screen seconds before it was said). 1) The composition moves
    (at most _LOCK_MOVE s, never onto another composition or a primary-source clip, never past the film) so its FIRST
    text lands on its words — the template's choreography stays whole; 2) every text said inside it moves onto its
    words, a word label word by word ("times"). Returns a longer duration when the last words fall after its end and the
    template allows it (the caller expands it again at that length), else 0."""
    tl = spec.get("timeline") or []
    if not tl or not words:
        return 0.0
    try:
        from xedit import pages_intro as PI
        from xedit import director as D
        sw = PI._script_timed(D.timed(job)[3], words) or words
    except Exception:                                            # noqa: BLE001
        sw = words
    toks = [str(w["w"]) for w in sw]
    w0, w1 = int(c.get("w0") or 0), int(c.get("w1") or 0)
    lo, hi = max(0, w0 - 4), min(len(sw), w1 + 16)
    t0, dur = float(c["t0"]), float(spec.get("duration") or (float(c["t1"]) - float(c["t0"])))
    hits = []                                                    # (template t, node, kind, said start(s), said end)
    for n in sorted(tl, key=lambda n: float(n.get("t") or 0.0)):
        if isinstance(n.get("words"), list) and n["words"]:
            ws = [str(w) for w in n["words"]]
            found = [None] * len(ws)
            at = lo
            for j, w in enumerate(ws):                           # the words that can be found ("otcovy", "rakve")…
                if len(w.strip()) >= 3:
                    i = _spoken_at(w, toks, at, hi)
                    if i is not None:
                        found[j] = i
                        at = i + 1
            anchor = next((j for j, i in enumerate(found) if i is not None), None)
            if anchor is not None:                               # …and the short ones beside them ("u")
                idx = [found[j] if found[j] is not None else found[anchor] + (j - anchor) for j in range(len(ws))]
                if all(0 <= i < len(sw) for i in idx) and idx == sorted(idx):
                    hits.append((float(n.get("t") or 0.0), n, "words", [float(sw[i]["s"]) for i in idx],
                                 float(sw[idx[-1]]["e"])))
            continue
        tx = _node_texts(n)[:1]
        if tx:
            i = _spoken_at(tx[0], toks, lo, hi)
            if i is not None:
                hits.append((float(n.get("t") or 0.0), n, "one", [float(sw[i]["s"])], float(sw[i]["e"])))
    if not hits:
        return 0.0
    tt, _n, _k, said, _e = hits[0]
    delta = (said[0] - 0.1) - (t0 + tt)
    try:
        pl = json.loads((_root(job) / "plan.json").read_text(encoding="utf-8"))
        others = [(float(x["t0"]), float(x["t1"])) for x in pl.get("compositions") or [] if x.get("k") != c.get("k")]
    except (OSError, ValueError):
        others = []
    others += [(a, b) for a, b, _w in _bite_spans(job)]
    film_end = float(sw[-1]["e"]) + 1.0 if sw else t0 + dur
    if abs(delta) > _LOCK_SLACK:
        move = max(-_LOCK_MOVE, min(_LOCK_MOVE, delta))
        while abs(move) > 0.1:
            a, b = t0 + move, t0 + move + dur
            if a >= 0 and b <= film_end and not any(a < y + 0.2 and x < b + 0.2 for x, y in others):
                break
            move = move * 0.5 if abs(move) > 0.2 else 0.0
        if abs(move) >= 0.1:
            c["t0"], c["t1"] = round(t0 + move, 3), round(float(c["t1"]) + move, 3)
            c["locked"] = round(move, 2)
            t0 += move
    if extend:                                                   # the last words after the end: a longer composition
        last = max(e for *_x, e in hits) + 0.45 - t0
        try:
            dmax = float(((D_lib_templates(c).get(c.get("template")) or {}).get("dur") or [0, dur])[1])
        except Exception:                                        # noqa: BLE001
            dmax = dur
        if ".x_" not in str(c.get("template") or ""):
            dmax = min(dmax, 5.0)                                # R8: the 5 s cap (a replica sequence runs its own)
        room = min([x for x, _y in others if x >= t0 + dur - 0.01] + [film_end]) - 0.2 - t0
        want = min(last, dmax, room)
        if want > dur + 0.3:
            c["t1"] = round(t0 + want, 3)
            return round(want, 3)
    for tt, n, kind, said, _e in hits[1:] if kind_first_is_anchor(hits) else hits:
        if kind == "words":
            rel = [round(x - 0.05 - t0, 3) for x in said]
            if all(0.0 <= x <= dur - 0.2 for x in rel):
                n["times"] = rel
                n["t"] = round(max(0.0, rel[0] - 0.05), 3)
                if n.get("dur") is not None:
                    n["dur"] = round(max(0.3, dur - n["t"]), 3)
        else:
            want = said[0] - 0.1 - t0
            if 0.0 <= want <= dur - 0.4 and abs(want - tt) <= _LOCK_MOVE and abs(want - tt) > _LOCK_SLACK:
                n["t"] = round(want, 3)
    return 0.0


def kind_first_is_anchor(hits: list) -> bool:
    """The first text is the composition's anchor (it was moved onto its words): a word list among the hits is still
    timed word by word, so only a single text is skipped."""
    return bool(hits) and hits[0][2] == "one"


def _spec_for(c: dict, pal: dict, total: float, words: list, job: Path) -> tuple:
    """(spec, spec path, out path, stamp) of a composition."""
    from xedit import director as D
    c2 = dict(c, slots=dict(c.get("slots") or {}))
    gone = _only_spoken(c2, words, job)
    if gone:                                     # never drawn with words the narration does not say (R6)
        raise ValueError("on-screen words the narration never says: " + "; ".join(gone))
    c = c2                                       # R11: a list slot keeps only its spoken lines
    word = _STAMP_WORD.get(_job_lang(job))       # R10 (Robin 10-16: "the animations in the video's language"): a stamp
    if word and c.get("template"):               # left empty prints its skill's English "CLASSIFIED" / "STAMP"
        tsl = (D_lib_templates(c).get(c["template"]) or {}).get("slots") or {}
        empty = [n for n in tsl if "stamp" in n and not str((c.get("slots") or {}).get(n) or "").strip()
                 and str((tsl[n] or {}).get("type")) in D.TEXT_SLOTS]
        if empty:
            c = dict(c, slots=dict(c.get("slots") or {}, **{n: word for n in empty}))
    spec = brand_skin(D.spec_of(c, pal, total, words))
    try:                                         # R10 (Robin 10-16, "u otcovy rakve" on screen seconds before it was
        if _word_lock(c, spec, words, job):      # said): every text lands on its spoken words — a composition whose
            spec = brand_skin(D.spec_of(c, pal, total, words))   # last words come after its end is made longer
            _word_lock(c, spec, words, job, extend=False)
    except Exception:                            # noqa: BLE001 - the template's own times then
        pass
    sp = _root(job) / f"comp_{str(c['k']).zfill(2)}.json"
    sp.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
    beat = re.sub(r"[^a-z0-9]+", "_", str(c.get("beat") or "beat").lower()).strip("_")[:20] or "beat"
    out = job / "motion" / f"xedit_{str(c['k']).zfill(2)}_{beat}.mp4"
    stamp = hashlib.sha1((json.dumps(spec, sort_keys=True) + VERSION + _pack_stamp(spec.get("packs"))).encode()
                         ).hexdigest()[:16]
    return spec, sp, out, stamp


def _fresh(out: Path, stamp: str) -> bool:
    st = out.with_suffix(".stamp")
    return out.exists() and st.exists() and st.read_text() == stamp


def _render_batch(items: list, log) -> None:
    """items = [(spec path, out, stamp)] rendered with ONE Chromium per skill-pack set (kits.render takes many scenes):
    the machine's browser gate is passed a few times per job, not twice per composition (10-15 midday: swap 16 GB, every
    browser start in every session waited up to 30 min in that gate)."""
    import tempfile
    import kits
    from xedit import xcomp
    groups = {}
    for sp, out, stamp in items:
        try:
            sc = xcomp.scene(sp)
        except Exception as e:                                   # noqa: BLE001 - one composition is never the video
            log(f"  xedit: {Path(out).name} has no scene — {type(e).__name__}: {str(e)[:160]}")
            continue
        groups.setdefault(tuple(sc.get("packs") or []), []).append((sc, Path(out), stamp))
    if len(groups) > 1 and os.environ.get("XEDIT_ONE_BROWSER", "1") != "0":
        # R7: ONE browser for every pack set — Cuba v6 started three (pages 80 s, r06 22 s, r06+ember+showcase 93 s),
        # each paying the browser start, the kit build and its textures again (~23 s of PAGES' 80 s was not drawing).
        # A failed union batch falls back to one browser per pack set for what it did not draw.
        union = tuple(sorted({p_ for key in groups for p_ in key}))
        alljobs = [j for js in groups.values() for j in js]
        _render_group(union, alljobs, log)
        groups = {k: [j for j in js if not j[1].exists()] for k, js in groups.items()}
        groups = {k: js for k, js in groups.items() if js}
    for key, jobs in groups.items():
        _render_group(key, jobs, log)


def _render_group(key: tuple, jobs: list, log) -> None:
    import tempfile
    import kits
    from xedit import xcomp
    if True:
        t_0 = time.time()
        log("  xedit: batch order: " + ",".join(f"{Path(out).stem}:{'+'.join(sc.get('packs') or [])}"
                                               for sc, out, _st in jobs))
        try:
            kit = xcomp.register(list(key) or None)
            for _sc, out, _st in jobs:
                out.unlink(missing_ok=True)
            tmp = xcomp.WORK / "tmp"
            tmp.mkdir(parents=True, exist_ok=True)
            old = tempfile.tempdir
            tempfile.tempdir = str(tmp)
            try:
                kits.render(kit, [(sc, out) for sc, out, _st in jobs], workers=1)
            finally:
                tempfile.tempdir = old
        except (Exception, SystemExit) as e:                     # noqa: BLE001
            log(f"  xedit: a render batch ({'+'.join(key) or 'all packs'}) failed — {type(e).__name__}: {str(e)[:200]}")
        for _sc, out, stamp in jobs:
            if out.exists():
                out.with_suffix(".stamp").write_text(stamp)
        log(f"  xedit: {sum(1 for _s, o, _t in jobs if o.exists())}/{len(jobs)} composition(s) drawn in one browser "
            f"({'+'.join(key) or 'all packs'}, {time.time() - t_0:.0f} s)")


SOUND_WORDS = (("door", "cell_door_slam"), ("slam", "cell_door_slam"), ("shimmer", "shimmer"), ("paper", "paper_whoosh"),
               ("tick", "soft_ticks"), ("typ", "typewriter"), ("boom", "low_boom_tail"), ("blip", "digital_blips"),
               ("beep", "digital_blips"), ("pop", "pop"), ("riser", "rising_whoosh"), ("rising", "rising_whoosh"),
               ("drone", "low_drone_swell"), ("swell", "low_drone_swell"), ("stamp", "stamp"), ("shutter", "shutter"),
               ("impact", "low_hit"), ("hit", "low_hit"), ("thud", "low_hit"), ("clack", "clack"), ("tear", "paper_tear"),
               ("whoosh", "whoosh"), ("swoosh", "swoosh"), ("wind", "wind_ambience"), ("marker", "marker"))


def spec_cues(spec: dict) -> list:
    """XCOMP-style cues [{t, sound, db}] of a spec without opening a browser: a library template's own sfx, else each
    node's registry sound at its start / end / settle."""
    if spec.get("_sfx"):
        return [{"t": float(c.get("t") or 0), "sound": str(c.get("sound") or "whoosh"), "db": float(c.get("db") or -14)}
                for c in spec["_sfx"] if isinstance(c, dict)]
    reg = P._registry()
    out = []
    for n in spec.get("timeline") or []:
        if not isinstance(n, dict):
            continue
        r = reg.get(str(n.get("skill"))) or {}
        r = r if isinstance(r, dict) else {}
        try:
            t = float(n.get("t") or 0)
            d = float(n.get("dur") or r.get("duration") or 1.0)
        except (TypeError, ValueError):                        # an expression the expansion left as text
            continue
        for c in r.get("sfx") or []:
            # R7: the library's new skills (bp_*, lib2_*) list their sounds as plain words ("whoosh"), the older
            # ones as {sound, at} — v7c crashed the whole XEDIT pass on the first plain word
            c = c if isinstance(c, dict) else {"sound": str(c), "at": "start"}
            at = str(c.get("at") or "start").lower()
            tt = t + d if at.startswith("end") else t + 0.6 * d if "settle" in at else t
            desc = str(c.get("sound") or "").lower()
            # Robin 10-22 (Concorde 2:01 THE DROOP NOSE: "doesn't fit at all"): a sound only for what really happens
            # on screen — diorama_scene's "whooshes as the statues enter" on a bare photo plate (no subject, nothing
            # enters) was the whoosh under a calm title card; "none — silence …" is no sound at all
            if re.match(r"\s*(none|silence)\b", desc) and "drone" not in desc:
                continue
            if "statue" in desc and not (n.get("subject") or n.get("occluder")):
                continue
            name = next((v for k, v in SOUND_WORDS if k in desc), "whoosh")
            soft = bool(re.search(r"\bsoft|faint|quiet|optional|airy|low under", desc))
            out.append({"t": round(tt, 3), "sound": name, "db": -16 if soft else -14, "soft": soft})
    return out


_SENTS = {}


def _script_line(c: dict, words: list) -> str:
    """The SCRIPT's words under a composition (the sentences its span touches), not the speech recogniser's: v4's
    words heard "an American YouTube spy plane" where the script says "U-2" — the coherence look then failed the
    page that printed "U-2 spy plane" as a mismatch."""
    try:
        job = Path(c.get("_job") or "")
        if not job.name:
            return ""
        if str(job) not in _SENTS:
            from xedit import director as D
            _SENTS[str(job)] = D.timed(job)[0]
        t0, t1 = float(c.get("t0") or 0), float(c.get("t1") or 0)
        out = [str(s_.get("text") or "") for s_ in _SENTS[str(job)]
               if float(s_.get("t0") or 0) < t1 - 0.2 and float(s_.get("t1") or 0) > t0 + 0.2]
        return " ".join(x for x in out if x)[:400]
    except Exception:                                            # noqa: BLE001 - the heard words then
        return ""


def D_lib_templates(c: dict) -> dict:
    from xedit import director as D
    return D.lib_templates({"family": c.get("family") or str(c.get("template") or "").split(".")[0]})


def _gate(engine, out: Path, c: dict, words: list, log, look_too: bool = True) -> list:
    """[] = passed; else the reasons (blank / static scan in code, then Claude's coherence look — R7: not again when
    the composition's stills already passed it before the full render, xedit/prestill.py)."""
    from xedit import gates as G
    why = []
    wf = G.white_flats(out)                       # R7: white / flat flashes — dissolved when short, else a failure
    if wf and not G.deflash(out, wf, log=log):
        why.append("white/flat frames for " + ", ".join(f"{a:.1f}-{b:.1f}s" for a, b in wf))
    sc = G.scan(out)
    if sc["blank"]:
        why.append(f"mostly black/empty for {sum(b - a for a, b in sc['blank']):.1f} s")
    if sc["static"]:
        why.append(f"nothing moves or happens for {max(b - a for a, b in sc['static']):.1f} s")
    if why:
        return why
    c["gate"] = dict(c.get("gate") or {}, scan=sc["stats"])
    if not look_too:
        return []
    return _look(engine, out, c, words, log)


def _look(engine, out: Path, c: dict, words: list, log, frames: list = None) -> list:
    """Claude's coherence + brand look — on the rendered file, or on its 3 stills drawn before the render (R7)."""
    from xedit import gates as G
    line = _script_line(c, words) or " ".join(str(words[i]["w"]) for i in range(int(c["w0"]), min(len(words), int(c["w1"]) + 1)))
    what = f"{c.get('beat')}: " + (c.get("template") or ", ".join(n["skill"] for n in c.get("nodes") or []))
    if str(c.get("template") or "").startswith("pages."):      # R6: the PAGES look is an extreme close-up of a real
        what += (" — PAGES: an extreme close-up of a REAL printed web page; words cut by the frame edge, a page      "
                 "filling the frame with no title and a fast camera dive are the intended design")
    if c.get("template"):                       # the device's own design (run 5a: face_scan's recognition dots and a
        try:                                    # name typing in were failed as "glitchy" / "cut off")
            tpl = D_lib_templates(c).get(c["template"]) or {}
            desc = str(tpl.get("use_when") or tpl.get("doc") or tpl.get("look") or "")
            # R7: the library's own examples ("'1:23 A.M.'", "'105 FLOORS'") are not this film's words — v7e's look
            # failed a 12:28 clock for "not the 01:23 described in the brief"
            desc = re.sub(r"\s*\((?:e\.g\.\s*)?['‘\"][^)]*\)", "", desc)
            desc = re.sub(r"['‘\"][^'’\"]{1,40}['’\"]", "(text)", desc)
            if desc:
                what += f" — the device as designed: {desc[:260]}"
            if ".x_" in str(c["template"]):                      # R10: a reviewed 1:1 replica SEQUENCE (the Kim film's
                what += (" — this is a 1:1 replica of a reviewed edit, several shots with cuts: letters that scramble"
                         " before they resolve into words (a decode), a frame that empties before the words land, a"
                         " glitch or a tear between shots and ink that floods into a map are its design, never broken"
                         " text or an empty frame")                     # DOSSIER open failed on its own decode frame)
        except Exception:                                        # noqa: BLE001
            pass
    brand = None
    try:                                         # R6: the brand is judged in the same look (a failed brand = a failed gate:
        sp = Path(str(out)).parent.parent / "xedit" / f"comp_{str(c['k']).zfill(2)}.json"     # re-plan / drop)
        brand = json.loads(sp.read_text(encoding="utf-8")).get("brand")
    except (OSError, ValueError, KeyError):
        brand = None
    co = G.coherence(engine, out, line, what, log=log, brand=brand, frames=frames)
    c["gate"] = dict(c.get("gate") or {}, coherence=co, on="stills" if frames else "render")
    try:                                         # d3: what this look saw (_looked_before reuses it only for the same)
        c["gate"]["look_key"] = _look_key(c, Path(str(out)).parent.parent)
    except Exception:                                            # noqa: BLE001 - looked at again then
        pass
    return [] if co.get("pass") else (co.get("reasons") or ["the coherence look failed it"])


def _trim_flat_ends(path: Path, dur: float, log=print) -> tuple:
    """(head, tail) seconds of EMPTY frames (>= 85 % flat ground) at a composition's start / end — a BLUEPRINT build
    starts on a bare field, its exit ends on one (v7: ~1 s of empty blue at 0:09, 0:30, 1:07, 1:38, 2:03). Cut off
    the file once (re-encoded, crf 16; <name>.trim.json remembers it, so a cached file keeps its timing); the
    composition then starts that much later — its events stay on their words — and the picture before runs on."""
    side = Path(path).with_suffix(".trim.json")
    try:
        d = json.loads(side.read_text(encoding="utf-8"))
        if d.get("mtime") == Path(path).stat().st_mtime:
            return float(d.get("head") or 0), float(d.get("tail") or 0)
    except (OSError, ValueError):
        pass
    head = tail = 0.0
    try:
        import tempfile
        from xedit import framegate as FG
        with tempfile.TemporaryDirectory(prefix="trim_") as td:
            for side_name, ss in (("a", 0.0), ("b", max(0.0, dur - 1.6))):
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ss:.3f}", "-t", "1.6", "-i", str(path),
                                "-vf", "fps=10,scale=192:-2", str(Path(td) / f"{side_name}_%03d.jpg")],
                               capture_output=True, timeout=120)
            fa = sorted(Path(td).glob("a_*.jpg"))
            fb = sorted(Path(td).glob("b_*.jpg"))
            k = 0
            while k < len(fa) and FG.ground(fa[k]) >= FG.EMPTY:
                k += 1
            head = round(k * 0.1, 2) if k < len(fa) else 0.0
            k = len(fb) - 1
            n = 0
            while k >= 0 and FG.ground(fb[k]) >= FG.EMPTY:
                k, n = k - 1, n + 1
            tail = round(n * 0.1, 2) if k >= 0 else 0.0
        if head < 0.15:
            head = 0.0
        if tail < 0.15:
            tail = 0.0
        if dur - head - tail < 1.5:                              # nearly all empty: the gates judge it, not the trim
            head = tail = 0.0
        if head or tail:
            tmp = Path(path).with_suffix(".trim.mp4")
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{head:.3f}", "-i", str(path), "-t",
                                f"{dur - head - tail:.3f}", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p",
                                "-an", str(tmp)], capture_output=True, timeout=600)
            if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 1000:
                tmp.replace(path)
                log(f"  xedit: {Path(path).name} — {head:.1f} s of empty field cut at the start, {tail:.1f} s at the end")
            else:
                tmp.unlink(missing_ok=True)
                head = tail = 0.0
        side.write_text(json.dumps({"head": head, "tail": tail, "mtime": Path(path).stat().st_mtime}), encoding="utf-8")
    except Exception as e:                                       # noqa: BLE001 - untrimmed then
        log(f"  xedit: trim of {Path(path).name} skipped — {type(e).__name__}: {str(e)[:80]}")
        return 0.0, 0.0
    return head, tail


def _flat_why(frames: list, template: str = "") -> list:
    """R8 code gate on a composition's stills (numpy + macOS Vision text boxes, no Claude): an EMPTY frame (>= 85 %
    flat ground, any colour) or TEXT ON A FLAT GROUND (designed text with < 25 % picture) fails it — the re-plan is
    told so (a real photo, footage, a map or a big drawn object instead of words on a field). A PAGES template is an
    extreme close-up of a REAL page (its words are the document, not designed text): only its empty frames fail it
    (10-21 Armáda: the cs.wikipedia cold open was dropped as 'text on a flat ground' in every run)."""
    try:
        from xedit import framegate as FG
        vs = [v for _f, v in FG.check_files(list(frames or []))]
        if str(template or "").startswith("pages."):
            vs = [dict(v, text_on_flat=False) for v in vs]
        bad = [FG.why(v) for v in vs if FG.why(v)]
    except Exception:                                            # noqa: BLE001 - the vision look then
        return []
    return [bad[0] + " — use a real photo, footage, a map or a large drawn object, never words on a field"] if bad else []


# R10 (Robin 10-16, a Czech film lost most of its compositions to the same few templates — heads.board_vanish's dissolve
# and roster.spot_colour's single colour never showed on an ordinary photo): the stills gate's verdict on each template,
# kept across films (the last GATE_KEEP looks); director.lib_templates stops offering a template that failed 3 of its
# last 4+ looks. XEDIT_GATE_STATS=0 = off.
GATE_STATS = Path.home() / ".frontier" / "xedit_gate_stats.json"
GATE_KEEP = 12
_GATE_LOCK = __import__("threading").Lock()


def gate_stat(tid, ok: bool) -> None:
    if not tid or os.environ.get("XEDIT_GATE_STATS", "1") == "0":
        return
    with _GATE_LOCK:
        try:
            d = json.loads(GATE_STATS.read_text(encoding="utf-8")) if GATE_STATS.exists() else {}
        except (OSError, ValueError):
            d = {}
        row = [int(x) for x in (d.get(str(tid)) or []) if x in (0, 1)][-(GATE_KEEP - 1):]
        d[str(tid)] = row + [1 if ok else 0]
        try:
            GATE_STATS.parent.mkdir(parents=True, exist_ok=True)
            tmp = GATE_STATS.with_name(GATE_STATS.name + ".tmp")
            tmp.write_text(json.dumps(d, indent=0, sort_keys=True), encoding="utf-8")
            tmp.replace(GATE_STATS)
        except OSError:
            pass


def _gate_times(c: dict, dur: float) -> list:
    """The stills the look judges: 25 / 55 / 85 % — for a replica SEQUENCE (x_*) the settled middles of its sections
    (20 / 45 / 68 %), never the last section's decode in mid-scramble (R10)."""
    from xedit import prestill as PS
    if ".x_" in str(c.get("template") or ""):
        d = max(0.3, float(dur or 0))
        return [round(d * 0.20, 3), round(d * 0.45, 3), round(d * 0.68, 3)]
    return PS.gate_times(dur)


# 10-22 (Robin: "potřebuju mít 20minutové video za hodinu"): XEDIT's own clock. It plans and draws while the footage
# is cut, so it costs the video nothing until it outlasts the footage: past its budget (XEDIT_BUDGET_S, else 36 s a film
# minute, at least 7 min — a 20-min film 12 min) no re-plan, repair, top-up or cover round starts and what passed is
# drawn; past 60 % of it no new web search or AI picture (the job's own pictures and footage frames only).
# XEDIT_BUDGET_S=0: no clock (as before 10-22).
_CLOCK: dict = {}


def budget_s(total_s: float) -> float:
    env = str(os.environ.get("XEDIT_BUDGET_S") or "").strip()
    if env:
        try:
            return float(env)
        except ValueError:
            pass
    return max(420.0, 36.0 * float(total_s or 0.0) / 60.0)


# 10-23 night plan (Robin: "20min video za hodinu", S3-02 + Fr-P9): XEDIT_CLOCK=footage — ONE clock a pipeline run
# (assets' run id), and it counts only the seconds XEDIT holds the video up. Concorde (fresh footage): stage 3 got a
# fresh 11.7 min after stage 2's; base1 (HEAD, footage cached): stage 2's early pass ran 1096 s on its 702-s budget and
# stage 3 then spent a NEW 702 s on top-up + 2 cover rounds (stage3.scene_dlcs 1176 s). Now:
#   - start_clock keeps this run's clock (stage 3 continues stage 2's budget instead of a fresh one); stage 3 is given
#     at least XEDIT_STAGE3_S (360 s) of it for the gates' re-plans, the top-up and the cover (stage3());
#   - seconds XEDIT spends hidden behind other work (XEDIT_PLAN_PARALLEL: the plan beside stage 3's maps / pages /
#     photos, clock_off) do not count; clock_on when the video waits for it (the join). XEDIT_EARLY_MAX_S (1500 s)
#     still stops a hidden pass that runs away (re-plans, web searches);
#   - a stage-2 pass that ended with no composition (planned before any footage existed) leaves stage 3 a fresh
#     clock, and the re-plans its blindness closed are opened again (director.reopen_blind).
# XEDIT_CLOCK=per_call (default): a new clock at every add_to_timeline, as on 10-22.
_CLOCK_LOCK = __import__("threading").RLock()       # the gates and the plan thread ask hurry() side by side


def shared_clock() -> bool:
    return str(os.environ.get("XEDIT_CLOCK") or "per_call").strip().lower() == "footage"


def _run_id(job) -> str:
    try:
        from xedit import assets as A
        return A._run_of(Path(job))
    except Exception:                                            # noqa: BLE001 - one run per process then
        return ""


def start_clock(job, total_s: float) -> float:
    import quality                    # the Quality dial: Fast 0.6x … Insane 2.5x the clock; XEDIT_BUDGET_S set = as is
    b = budget_s(total_s) * float(quality.knob_unless("XEDIT_BUDGET_S", "xedit_budget_mult", job, 1.0))
    key = str(Path(job))
    if shared_clock():
        run = _run_id(job)
        with _CLOCK_LOCK:
            c = _CLOCK.get(key)
            if isinstance(c, dict) and c.get("run") == run:
                return float(c["budget"])                        # this run's clock goes on
            now = time.time()
            _CLOCK[key] = {"run": run, "start": now, "budget": b, "extra": 0.0, "on_s": 0.0, "off_s": 0.0,
                           "since": now, "hidden": False} if b > 0 else None
        return b
    # d3 (XEDIT_CLOCK_RUN, default on): the per-call clock carries its run — the long-running app keeps _CLOCK, and a
    # second run of the same job asking hurry() before its own start_clock (XEDIT_EARLY_AT=footage: early_head) found
    # the last run's expired clock: no web search, no cut-out completion. =0: as before
    _CLOCK[key] = (time.time(), b, _run_id(job)) if b > 0 else None
    return b


def _tick(c: dict) -> None:
    with _CLOCK_LOCK:
        now = time.time()
        if not c.get("paused"):                                  # d3: between two passes nothing counts
            c["off_s" if c.get("hidden") else "on_s"] += max(0.0, now - float(c.get("since") or now))
        c["since"] = now


def clock_off(job, why: str = "") -> None:
    """XEDIT works off the critical path from now (why: what the video does meanwhile) — its seconds do not count
    against this run's budget (shared clock only)."""
    with _CLOCK_LOCK:
        c = _CLOCK.get(str(Path(job)))
        if isinstance(c, dict) and not c.get("hidden"):
            _tick(c)
            c["hidden"], c["why_off"] = True, why or "off the critical path"
            c["off0"] = c["off_s"]                               # d3: where this hidden stretch began (hurry)


def clock_on(job) -> None:
    """The video waits for XEDIT from now: its seconds count again."""
    with _CLOCK_LOCK:
        c = _CLOCK.get(str(Path(job)))
        if isinstance(c, dict) and (c.get("hidden") or c.get("paused")):
            _tick(c)
            c["hidden"] = c["paused"] = False


# d3 10-23: XEDIT_CLOCK=footage is meant to count "only the seconds XEDIT holds the video up" — but its clock ran on
# wall time from the stage-2 pass to stage 3: every second the footage step still cut beside the stage-2 pass (the video
# waits for the footage then, not for XEDIT), and every second between the passes (stage 3's graphics, maps, pages and
# photo scenes) counted as XEDIT's, so stage 3 nearly always found the budget spent and got only XEDIT_STAGE3_S, and a
# fresh 30-40 min footage step spent the whole budget on hidden work. XEDIT_CLOCK_CRITICAL (default on; only with
# XEDIT_CLOCK=footage, =0: as before): the stage-2 pass is off the clock (hidden: XEDIT_EARLY_MAX_S still stops one that
# runs away) until the footage step is done (make_video hands its future in: beside()), and a finished pass pauses the
# clock (nothing counts) until the next one starts (add_to_timeline / stage3 -> clock_on). A footage step that is
# already done (fix1: the footage cached) changes nothing in stage 2.
_BESIDE: dict = {}


def _critical() -> bool:
    return shared_clock() and os.environ.get("XEDIT_CLOCK_CRITICAL", "1") != "0"


def clock_pause(job) -> None:
    """An XEDIT pass is over: nothing counts until the next one turns the clock on (shared clock, XEDIT_CLOCK_CRITICAL)."""
    try:
        if not _critical():
            return
        with _CLOCK_LOCK:
            c = _CLOCK.get(str(Path(job)))
            if isinstance(c, dict) and not c.get("paused"):
                _tick(c)
                c["paused"], c["hidden"] = True, False
    except Exception:                                            # noqa: BLE001 - the clock runs on then, as before
        pass


def beside(job, fut) -> None:
    """The stage-2 XEDIT pass of `job` runs beside `fut` (the footage step's future): add_to_timeline keeps the shared
    clock off until it is done. Nothing with the per-call clock, XEDIT_CLOCK_CRITICAL=0 or no future."""
    if fut is not None and _critical():
        _BESIDE[str(Path(job))] = fut


def _footage_in(job) -> None:
    """The footage step ended: a stage-2 pass still hidden beside it counts from now (a paused clock stays paused)."""
    with _CLOCK_LOCK:
        c = _CLOCK.get(str(Path(job)))
        if isinstance(c, dict) and c.get("hidden") and not c.get("paused"):
            _tick(c)
            c["hidden"] = False


def _hide_beside(job, log=print) -> bool:
    """add_to_timeline, once its clock is set: a footage step still running (beside()) keeps the clock off until it
    ends (its done-callback turns it on). True when the clock went off."""
    fut = _BESIDE.pop(str(Path(job)), None)
    if fut is None or not _critical() or not isinstance(_CLOCK.get(str(Path(job))), dict):
        return False
    try:
        if fut.done():
            return False
        clock_off(job, "beside the footage step")
        fut.add_done_callback(lambda _f: _footage_in(job))       # runs at once when it ended in between
    except Exception:                                            # noqa: BLE001 - counted as before then
        _footage_in(job)
        return False
    log("  xedit: the footage is still being cut — this pass is off the clock until it is in (XEDIT_CLOCK_CRITICAL)")
    return True


def clock_left(job) -> float:
    """Critical-path seconds left of this run's budget (shared clock only; inf without one)."""
    c = _CLOCK.get(str(Path(job)))
    if not isinstance(c, dict):
        return float("inf")
    _tick(c)
    return float(c["budget"]) + float(c.get("extra") or 0.0) - float(c["on_s"])


def stage3(job, log=print, cap: float = None) -> None:
    """Stage 3's XEDIT step begins (the video waits for it): the shared clock counts again and keeps at least
    XEDIT_STAGE3_S for the gates' re-plans, the top-up and the cover. cap (f1_stage3, XEDIT_STAGE3_AFTER_WAIT=1): at
    most this many seconds are added (None: what the minimum needs, as before)."""
    clock_on(job)
    c = _CLOCK.get(str(Path(job)))
    if not isinstance(c, dict):
        return
    need = float(os.environ.get("XEDIT_STAGE3_S") or 360.0)
    left = clock_left(job)
    if left < need:
        add = need - left if cap is None else min(need - left, max(0.0, float(cap)))
        if add <= 0:
            return
        c["extra"] = float(c.get("extra") or 0.0) + add
        log(f"  xedit: {max(0.0, left) / 60:.1f} min of this run's budget left — stage 3 gets "
            f"{(left + add) / 60:.1f} min for the gates, the top-up and the cover (XEDIT_STAGE3_S)")


def hurry(job, frac: float = 1.0) -> bool:
    """Past `frac` of this job's XEDIT budget (no clock started, or XEDIT_BUDGET_S=0: never)."""
    c = _CLOCK.get(str(Path(job))) if job is not None else None
    if c and _other_run(job, c):
        return False                                             # d3: an earlier run's clock — this run has none yet
    if isinstance(c, dict):                                      # XEDIT_CLOCK=footage: critical seconds only
        _tick(c)
        # e5 (XEDIT_EARLY_AT=bank): the picture bank's hidden stretches carry their own limit (bank_begin sets it)
        early_max = float(c["early_max"]) if c.get("early_max") is not None else \
            float(os.environ.get("XEDIT_EARLY_MAX_S") or 1500.0)               # (XEDIT_BANK_MAX_S=0: no limit)
        # d3 (XEDIT_CLOCK_CRITICAL): XEDIT_EARLY_MAX_S stops the hidden stretch that runs NOW — off_s is never reset,
        # so a stage-2 pass hidden 1600 s beside a fresh footage step left stage 3 hurried from its first second
        # (clock_left 702 s: no top-up, no cover, no re-plan, no web search). =0: every hidden second of the run, as c4
        if _critical():
            off = float(c["off_s"]) - float(c.get("off0") or 0.0) if c.get("hidden") else 0.0
        else:
            off = float(c["off_s"])
        return c["on_s"] > frac * (float(c["budget"]) + float(c.get("extra") or 0.0)) or \
            (early_max > 0 and off > frac * early_max)
    return bool(c) and time.time() - c[0] > frac * c[1]


def _other_run(job, c) -> bool:
    """d3 (XEDIT_CLOCK_RUN): `c` (a per-call tuple or the shared clock) was started by another pipeline run of `job`."""
    if os.environ.get("XEDIT_CLOCK_RUN", "1") == "0":
        return False
    run = c.get("run") if isinstance(c, dict) else (c[2] if len(c) > 2 else None)
    return run is not None and run != _run_id(job)


# d3 10-23 (fix1, Concorde clone with its footage cached: "xedit: time budget 11.7 min (XEDIT_BUDGET_S)", then
# stage2.xedit_early 1047.8 s and stage3.scene_dlcs 1189 s): the budget was a soft clock. hurry() was asked where a
# top-up or a cover ROUND began and before a gate's re-plan, never inside a round: a top-up begun at 11 min still asked
# the director for every person intro and up to 8 stretches (2 asks each, ~25 s apiece, one after another), a cover
# round begun in time asked for every minute without a composition (2 tries a minute), and the "no AI picture past 60 %"
# rule missed the cut-out completion. XEDIT_CEILING (default on; =0: as before): past the budget no NEW director round
# starts anywhere (director.replace refuses before any Claude call; the cover's cold open keeps its own,
# XEDIT_COLD_OPEN_ALWAYS), a top-up stretch or a minute is served as if this run's re-plans were closed (10-21: its
# spare, else a composition made in code — never a Claude design), and past 60 % no cut-out is completed by AI and no
# further archive query is searched. What already passed is drawn; a new composition's first gate (its stills look)
# still runs.
_CEIL_SAID: set = set()


def ceiling_on() -> bool:
    return os.environ.get("XEDIT_CEILING", "1") != "0"


def ceiling(job, comp: dict = None, log=None) -> bool:
    """True = past this run's XEDIT budget with XEDIT_CEILING on: no new director round for `comp` (None: any work that
    is not the cold open's). The cover's cold-open design (beat "intro") is never refused while XEDIT_COLD_OPEN_ALWAYS is
    on. The first refusal of a run says so once."""
    if job is None or not ceiling_on() or not hurry(job):
        return False
    if comp is not None and str(comp.get("beat") or "") == "intro" and \
            os.environ.get("XEDIT_COLD_OPEN_ALWAYS", "1") != "0":
        return False
    key = (str(Path(job)), _run_id(job))
    if log is not None and key not in _CEIL_SAID:
        _CEIL_SAID.add(key)
        log("  xedit: the time budget is spent — no new director round from here (the cold open keeps its own); a "
            "stretch or a minute takes its spare or a composition made in code, what passed is drawn (XEDIT_CEILING=0:"
            " as before)")
    return True


def _look_key(c: dict, job) -> str:
    """What a coherence look judges, without the timing (a word-lock re-timing keeps it): the template, its words, the
    pictures it was given, the brand and the drawing code (VERSION + the skill packs, from the spec on disk)."""
    try:
        spec = json.loads((_root(Path(job)) / f"comp_{str(c['k']).zfill(2)}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError):
        spec = {}
    pics = {str(a): str(r.get("src") or r.get("orig") or "") for a, r in (c.get("recs") or {}).items()
            if isinstance(r, dict)}
    body = {"template": c.get("template"), "family": c.get("family"), "slots": c.get("slots"), "pics": pics,
            "skills": [n.get("skill") for n in c.get("nodes") or [] if isinstance(n, dict)],
            "brand": spec.get("brand"), "code": VERSION + _pack_stamp(spec.get("packs"))}
    return hashlib.sha1(json.dumps(body, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def _looked_before(job, c: dict) -> bool:
    """XEDIT_CEILING, past the budget: a composition Claude's coherence look already passed in this film (its gate
    record) and drawn again (its spec changed) gets the code gates only — no second look; only when the look saw what
    is drawn now (its look_key: the same template, words, pictures, brand and drawing code — a record without one, or a
    changed picture, is looked at again)."""
    g = c.get("gate") or {}
    if not ((g.get("coherence") or {}).get("pass") and g.get("look_key")) or not ceiling(job):
        return False
    try:
        return g["look_key"] == _look_key(c, job)
    except Exception:                                            # noqa: BLE001
        return False


GATE_PAR = int(os.environ.get("XEDIT_GATE_PAR") or 4)


def _side_by_side(fn, items: list) -> list:
    """fn over items, GATE_PAR at once (10-22, Robin "hlavní je rychlost": the stills gate's code checks and Claude looks
    ran one composition after another — 16 looks, 69 s of the Armáda's 223-s gate); results in the items' order."""
    if len(items) <= 1 or GATE_PAR <= 1:
        return [fn(x) for x in items]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(GATE_PAR, len(items)), thread_name_prefix="xgate") as ex:
        return list(ex.map(fn, items))


def _prestill(engine, job: Path, pl: dict, pal: dict, total: float, words: list, look, first: list, dropped: list,
              looked: set, log, stop=None) -> list:
    """R7: each composition to draw is LOOKED AT as 3 stills (one browser for all, xedit/prestill.py) before its full
    render; a failed one is re-planned (director.replace, picture-free templates preferred) and its stills looked at
    again; what fails twice is dropped BEFORE any full render. Returns `first` without the dropped ones (a passed
    composition's id goes into `looked`: the full render then gets the code gates only). XEDIT_PRESTILL=0 = off.
    stop (f1_stage3, the bank drawing ahead): a callable — True before a round raises BankStopped."""
    if engine is None or os.environ.get("XEDIT_PRESTILL", "1") == "0":
        return first
    from xedit import director as D
    from xedit import prestill as PS
    cand = [(i, c, spec, out, it) for i, (c, spec, out, need, it) in enumerate(first) if need]
    if not cand:
        return first
    sdir = _root(job) / "stills_pre"
    shutil.rmtree(sdir, ignore_errors=True)
    t_0 = time.time()
    try:                                  # R8 #6: a big title that does not stand alone is re-planned before drawing
        bad_titles = D.titles_check(engine, [c for _i, c, _s, _o, _it in cand], words, pal)
    except Exception:                                            # noqa: BLE001
        bad_titles = {}
    got = PS.shots([(i, it[0], _gate_times(c, spec["duration"]), sdir / f"c{str(c['k']).zfill(2)}")
                    for i, c, spec, out, it in cand], log)
    out_first, redo = list(first), []

    def verdict(item):
        i, c, spec, out, it = item
        fr = got.get(i)
        if not fr:
            return i, None                                       # not looked at: gated after its full render
        c["_job"] = str(job)
        tpl = c.get("template")
        if c.get("trusted") or _looked_before(job, c):   # R10: a replica built in code on verified real photos and
            return i, _flat_why(fr, tpl)         # spoken words (the DOSSIER cold open): the frame gates only, not the
        return i, (([bad_titles[c["k"]]] if c["k"] in bad_titles else []) or _flat_why(fr, tpl) or   # look — it failed
                   _look(engine, out, c, words, log, frames=fr))         # its own designed decode / static frame / ink map

    verdicts = dict(_side_by_side(verdict, cand))
    par, fails = _replan_par(), []

    def replanned(i, c, why, new):
        if not new:
            dropped.append({"k": c["k"], "beat": c.get("beat"), "why": why})
            return
        new["k"] = c["k"]
        try:
            spec2, sp2, out2, stamp2 = _spec_for(new, pal, total, words, job)
        except Exception as e:                                   # noqa: BLE001
            dropped.append({"k": c["k"], "beat": c.get("beat"), "why": why + [str(e)[:140]]})
            return
        redo.append((i, new, spec2, out2, (sp2, out2, stamp2), why))
    for i, c, spec, out, it in cand:
        if not got.get(i):
            continue
        why = verdicts.get(i) or []
        gate_stat(c.get("template"), not why)                    # R10: the gate's record across films
        if not why:
            looked.add(id(c))
            continue
        log(f"  xedit gate (stills): composition {c['k']} ({c.get('beat')}) failed — {'; '.join(why)[:200]} — "
            f"re-planning once, before any full render")
        out_first[i] = None
        _halt(stop, "the stills gate")
        if par:                                                  # f1_stage3: the round's re-plans side by side
            fails.append((i, c, why))
            continue
        replanned(i, c, why, _second_chance(engine, job, pl, pal, c, why, look, log))   # 10-22: past the budget a
    if fails:                                                                            # failure is dropped
        news = _second_chances(engine, job, pl, pal, [(c, why) for _i, c, why in fails], look, log)
        for (i, c, why), new in zip(fails, news):
            replanned(i, c, why, new)
    # R11 (Robin 10-16, 'Armáda…' run 1: 14 planned, 9 dropped after ONE re-plan each): up to XEDIT_REPLANS rounds,
    # every round a template of a family the composition has not tried yet
    rounds, rnd, n_redo = max(1, int(os.environ.get("XEDIT_REPLANS", "3") or 3)), 1, len(redo)
    while redo:
        _halt(stop, f"the stills gate, round {rnd + 1}")
        got2 = PS.shots([(i, it2[0], PS.gate_times(spec2["duration"]), sdir / f"c{str(n['k']).zfill(2)}_r{rnd}")
                         for i, n, spec2, out2, it2, _w in redo], log)
        nxt = []

        def verdict2(item):
            i, new, spec2, out2, it2, _w0 = item
            new["_job"] = str(job)
            fr = got2.get(i)
            return i, ((_flat_why(fr, new.get("template")) or _look(engine, out2, new, words, log, frames=fr))
                       if fr else [])

        verdicts2 = dict(_side_by_side(verdict2, redo))

        def ask_of(new, why0, why2):
            tried = [t for t in (new.get("_tried") or []) + [new.get("template")] if t]
            fams = sorted({str(t).split(".")[0] for t in tried})
            # the instruction first, each reason capped (10-22: a long legibility reason pushed it past [WHY][:600])
            ask_why = [f"already tried here and failed: {', '.join(tried)} — choose a template of ANOTHER family "
                       f"than {', '.join(fams)}"] + [str(w)[:180] for w in why0[-2:] + why2[:2]]
            others = [x for x in pl.get("compositions") or [] if x.get("k") != new.get("k")]
            return tried, ask_why, others

        def ask_one(j):
            _i, new, _s, _o, _it, why0 = redo[j]
            _t, ask_why, others = ask_of(new, why0, verdicts2.get(redo[j][0]) or [])
            return D.replace(engine, job, dict(pal, _used=D.used_of(others)), dict(new, replaced=False), ask_why,
                             look or {}, pl.get("blocked") or [], pl.get("title") or "", log,
                             inventory=pl.get("inventory"), robust_only=True)
        nws = {}
        if par:                                                  # f1_stage3: this round's re-plans side by side
            js = [j for j, x in enumerate(redo) if (verdicts2.get(x[0]) or []) and rnd < rounds and not hurry(job)]
            nws = dict(zip(js, _side_by_side(ask_one, js)))
        for j, (i, new, spec2, out2, it2, why0) in enumerate(redo):
            fr = got2.get(i)
            why2 = verdicts2.get(i) or []
            if fr:
                gate_stat(new.get("template"), not why2)
            if (j in nws) if par else (why2 and rnd < rounds and not hurry(job)):
                tried, _a, _o = ask_of(new, why0, why2)
                nw = nws[j] if j in nws else ask_one(j)
                if nw and nw.get("template") not in tried:
                    nw["k"], nw["_tried"] = new["k"], tried
                    try:
                        s3, sp3, o3, st3 = _spec_for(nw, pal, total, words, job)
                        log(f"  xedit gate (stills): composition {new['k']} failed again ({'; '.join(why2)[:120]}) — "
                            f"round {rnd + 1}: {nw.get('template')}")
                        nxt.append((i, nw, s3, o3, (sp3, o3, st3), why0 + why2))
                        n_redo += 1
                        continue
                    except Exception as e:                       # noqa: BLE001 - dropped below
                        why2 = why2 + [str(e)[:140]]
            if why2:
                log(f"  xedit gate (stills): composition {new['k']} dropped after its re-plan — {'; '.join(why2)[:200]}")
                dropped.append({"k": new["k"], "beat": new.get("beat"), "why": why0 + why2})
                continue
            if fr:
                looked.add(id(new))
            out_first[i] = (new, spec2, out2, True, it2)
        redo, rnd = nxt, rnd + 1
    kept = [x for x in out_first if x is not None]
    log(f"  xedit gate (stills): {len(cand)} looked at in {time.time() - t_0:.0f} s — {len(kept) - (len(first) - len(cand))} "
        f"go to the full render, {len(first) - len(kept)} dropped before drawing, {n_redo} re-plan(s)")
    return kept


class BankStopped(Exception):
    """f1_stage3: the bank thread was stopped while it gated / drew (XEDIT_BANK_DRAW) — render() keeps nothing of it
    (plan.json is not written: stage 3, if it runs, gates and draws as before)."""


def _halt(stop, where: str) -> None:
    if stop is not None and stop():
        raise BankStopped(where)


def render(job, force: bool = False, log=print, only: list = None, engine=None, look: dict = None,
           stop=None) -> list:
    """[(start, path, dur)] of the planned compositions + transition comps: drawn in batches (one browser per pack
    set), each composition GATED (blank / static scan + Claude's coherence look on 3 frames); a failed one is
    re-planned ONCE with another skill or picture (director.replace), else dropped — the footage stays. Then the SFX
    kit and the sound marks (every XEDIT event structural: it lands in the mix in every register).
    stop (f1_stage3, XEDIT_BANK_DRAW: the bank thread draws): a callable asked before the machine is taken, before each
    gate round and before each batch — True raises BankStopped (nothing written). None: as before."""
    from xedit import director as D
    job = Path(job)
    pf = _root(job) / "plan.json"
    pl = json.loads(pf.read_text(encoding="utf-8"))
    pal = pl.get("palette") or {}
    if (look or {}).get("brand") and not pal.get("brand"):
        pal["brand"] = look["brand"]
    total = float(pl.get("total") or 0)
    _, words, _, _ = D.timed(job)
    (job / "motion").mkdir(exist_ok=True)
    comps = [c for c in pl.get("compositions") or [] if only is None or int(c["k"]) in only]
    waiting = [{"k": c["k"], "beat": c.get("beat"), "why": ["planned beside the footage: its pictures never came"]}
               for c in comps if c.get("bank_wait")]               # e5: a stand-in is never drawn (finish_pending first)
    if waiting:
        log(f"  xedit: {len(waiting)} composition(s) still wait for the footage's pictures — left out, not drawn")
        comps = [c for c in comps if not c.get("bank_wait")]
    t_r = time.time()
    # d3 (XEDIT_IDLE_RENDER, default on): the specs and their stamps first — a pass whose compositions are all drawn
    # and gated already (stage 3 after a stage-2 pass that drew them, transitions off) opens no browser, so it neither
    # waits for the machine (_wait_machine: up to 20 min below memory level 30 / 10 GB free) nor takes the GPU lock; one
    # with something to draw, to gate (no gate record yet) or to re-plan (a failed gate) takes it as before. =0: always
    idle_ok = os.environ.get("XEDIT_IDLE_RENDER", "1") != "0"
    with contextlib.ExitStack() as _machine:
        held = []

        def _take():                                             # the machine, once, before anything is drawn
            if not held:
                if stop is None:
                    _wait_machine(log)
                else:
                    _wait_machine(log, stop=stop)
                    _halt(stop, "waiting for the machine")
                _machine.enter_context(machine_lock(f"xedit {job.name[:40]}"))
                held.append(1)
        if not idle_ok:
            _take()
        first, unbuilt = [], []
        for c in comps:
            try:
                spec, sp, out, stamp = _spec_for(c, pal, total, words, job)
            except Exception as e:                               # noqa: BLE001 - this composition only
                log(f"  xedit: composition {c['k']} not drawn — {type(e).__name__}: {str(e)[:140]}")
                unbuilt.append({"k": c["k"], "beat": c.get("beat"), "why": [f"{type(e).__name__}: {str(e)[:140]}"]})
                continue
            first.append((c, spec, out, force or not _fresh(out, stamp), (sp, out, stamp)))
        if any(x[3] or "gate" not in x[0] for x in first) or (pl.get("cfg") or {}).get("transitions") is True:
            _take()                                              # something to draw or gate: the machine as before
        dropped, looked = [], set()
        _halt(stop, "before the stills gate")
        first = _prestill(engine, job, pl, pal, total, words, look, first, dropped, looked, log,
                          **({"stop": stop} if stop is not None else {}))
        comps = [c for c, *_x in first]
        trans = transitions(job, pl, comps, pal, total, log)
        todo = [it for _c, _s, _o, need, it in first if need] + [it for _t, _o, _s, need, it in trans if need]
        if todo:
            _halt(stop, "before the drawing")
            log(f"xedit: drawing {len(todo)} composition(s) in batches (one browser per pack set)…")
            _render_batch(todo, log)
        kept, failed = [], []
        for c, spec, out, need, _it in first:
            c["_job"] = str(job)
            why = ["the render failed"] if not out.exists() else (
                _gate(engine, out, c, words, log, look_too=id(c) not in looked and not _looked_before(job, c))
                if need or "gate" not in c else [])
            (failed if why else kept).append((c, spec, out, why))
        redo = []
        if failed:
            _halt(stop, "before the render gate's re-plans")
            _take()                                              # a re-plan sources pictures (a browser, maybe)
        news = None
        if len(failed) > 1 and engine is not None and _replan_par():     # f1_stage3: side by side
            for c, spec, out, why in failed:
                log(f"  xedit gate: composition {c['k']} ({c.get('beat')}) failed — {'; '.join(why)[:200]}"
                    " — re-planning once")
            news = _second_chances(engine, job, pl, pal, [(c, why) for c, _s, _o, why in failed], look, log)
        for j, (c, spec, out, why) in enumerate(failed):
            if news is None:
                log(f"  xedit gate: composition {c['k']} ({c.get('beat')}) failed — {'; '.join(why)[:200]}"
                    + (" — re-planning once" if engine is not None else ""))
            new = _second_chance(engine, job, pl, pal, c, why, look, log) if news is None else news[j]
            if out.exists():
                out.unlink(missing_ok=True)
            if new:
                new["k"] = c["k"]
                try:
                    spec2, sp2, out2, stamp2 = _spec_for(new, pal, total, words, job)
                    redo.append((new, spec2, out2, (sp2, out2, stamp2), why))
                except Exception as e:                           # noqa: BLE001
                    dropped.append({"k": c["k"], "beat": c.get("beat"), "why": why + [str(e)[:140]]})
            else:
                dropped.append({"k": c["k"], "beat": c.get("beat"), "why": why})
        if redo:
            _halt(stop, "before the re-plans' drawing")
            _take()
            _render_batch([it for _n, _s, _o, it, _w in redo], log)
            for new, spec2, out2, _it, why0 in redo:
                new["_job"] = str(job)
                why2 = ["the render failed"] if not out2.exists() else _gate(engine, out2, new, words, log)
                if why2:
                    log(f"  xedit gate: composition {new['k']} dropped after its re-plan — {'; '.join(why2)[:200]}")
                    dropped.append({"k": new["k"], "beat": new.get("beat"), "why": why0 + why2})
                    out2.unlink(missing_ok=True)
                else:
                    kept.append((new, spec2, out2, []))
    replaced = sum(1 for c, _s, _o, _w in kept if c.get("replaced"))
    pl["compositions"] = [c for c, _s, _o, _w in kept]
    pl["dropped"] = dropped + unbuilt + waiting
    pl["transitions"] = [t for t, _o, _s, _n, _i in trans if _o.exists()]
    pl["render_s"] = round(time.time() - t_r, 1)
    pf.write_text(json.dumps(pl, indent=1, ensure_ascii=False), encoding="utf-8")
    got, marks, pol = [], [], cue_policy(look)                  # the film's register sets the cues' levels
    for c, p, spec in [(c, o, s) for c, s, o, _w in kept] + [(t, o, s) for t, o, s, _n, _i in trans]:
        p = Path(p)
        if not p.exists():
            continue
        start, dur = round(float(c["t0"]), 3), round(float(spec["duration"]), 3)
        head, tail = _trim_flat_ends(p, dur, log)                # R8: no empty entry / exit field on screen
        start, dur = round(start + head, 3), round(dur - head - tail, 3)
        cues, calm = comp_cues(spec, head, dur, tail, pol)
        p.with_suffix(".sfx.json").write_text(json.dumps([cu[:3] for cu in cues]), encoding="utf-8")
        marks += cue_marks(c, start, cues, calm, pol)
        got.append((start, str(p), dur))
    marks += label_marks(job, pol)
    smf = job / "sound_marks.json"
    try:
        old = [x for x in json.loads(smf.read_text(encoding="utf-8")) if x.get("src") not in ("xedit", "xedit-labels")] \
            if smf.exists() else []
    except (OSError, ValueError):
        old = []
    smf.write_text(json.dumps(old + marks, indent=1), encoding="utf-8")
    kit = sfx_kit(job, {m["name"] for m in old + marks} | {"sub_boom", "sub_drop", "whoosh", "hit"}, log)
    log(f"xedit: sfx: {len(marks)} placed ({sum(1 for m in marks if m['src'] == 'xedit')} composition events, "
        f"{sum(1 for m in marks if m['src'] == 'xedit-labels')} label pops) · kit {kit} Epidemic file(s) in job/sound/sfx"
        f" · gates: {len(dropped)} dropped, {replaced} re-planned · {len(pl['transitions'])} transition comp(s)")
    return got


# ── SFX: the Epidemic kit (Robin's licence, shipignored) as job/sound/sfx/<name>_N.wav for soundmix ──────────────────
KIT_DIR = FRONTIER / "assets" / "sfx" / "es" / "xedit"
KIT_MAP = {"whoosh": ["swoosh", "whoosh_deep"], "paper": ["paper_whoosh", "page_flip"], "hit": ["impact"],
           "stamp_thud": ["stamp", "door_slam"], "sub_drop": ["sub_drop"], "sub_boom": ["boom_tail"],
           "reverse_swell": ["reverse"], "riser": ["riser"], "rumble": ["boom_tail"], "ping": ["shimmer"],
           "clock_tick": ["click_ui"], "typekey": ["typing"], "shutter": ["shutter"], "pop": ["pop"],
           "blip8": ["scan"], "scribble": ["marker"], "heartbeat": ["heartbeat"], "glitch": ["glitch"],
           "static": ["radio_static"], "flash": ["light_flare"], "cash": ["cash"], "tape": ["tape_rip"],
           "film_burn": ["projector"], "click": ["click_ui"], "whip": ["swoosh"], "sub_thump": ["impact"]}


def sfx_kit(job: Path, names: set, log=print) -> int:
    """Copy the kit's recordings for every sound the plan uses into job/sound/sfx/<name>_N.wav (soundmix.sound reads
    them before its synth). Returns how many files the job's kit holds."""
    try:
        idx = json.loads((KIT_DIR / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    d = Path(job) / "sound" / "sfx"
    d.mkdir(parents=True, exist_ok=True)
    import shutil
    for name in sorted(names):
        files = []
        for cue in KIT_MAP.get(name, []):
            files += [KIT_DIR / x["file"] for x in idx.get(cue) or [] if (KIT_DIR / x["file"]).exists()]
        for n, f in enumerate(files[:4], 1):
            dst = d / f"{name}_{n}.wav"
            if not dst.exists():
                shutil.copy2(f, dst)
    return len(list(d.glob("*.wav")))


def label_marks(job: Path, policy: dict = None) -> list:
    """A pop/click on every director label (overlays.json) — Robin: every label pop lands in the mix (at the
    register's label_db, soundplan.XEDIT)."""
    P = policy or R6_POLICY
    try:
        items = json.loads((Path(job) / "overlays.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        try:
            t = float(it.get("t", it.get("start")))
        except (TypeError, ValueError, AttributeError):
            continue
        out.append({"t": round(t, 3), "name": "pop" if str(it.get("kind") or "") != "stamp" else "stamp_thud",
                    "db": float(P.get("label_db") or -12.0), "align": "attack", "structural": True, "why": "label",
                    "src": "xedit-labels", "meter": P.get("meter") or "rms50"})
    return out


# ── TRANSITION comps between two of the film's own pictures (INTEGRATION §6) ──────────────────────────────────────
def _pictures(job: Path) -> list:
    """[(t0, t1, path)] the film's own pictures per narration window (clips.json windows + real_stills.json) ON THE
    VOICE'S CLOCK (xedit.stills._sentence_clock: needs.json is timed before XEDIT pace compression — run 5a-5's
    transitions showed Ford's photo under Bush's line); a pick whose title is about something else is left out."""
    from xedit import stills as S
    out = []
    try:
        needs = [n for n in json.loads((job / "youtube" / "needs.json").read_text(encoding="utf-8")) if isinstance(n, dict)]
    except (OSError, ValueError):
        needs = []
    clock = S._sentence_clock(job)
    starts = sorted(set(clock.values()))
    runtime = max([float(n.get("t") or 0) + float(n.get("dur") or 0) for n in needs] or [0.0])
    k = (max(starts) / max(1e-6, max(float(n.get("t") or 0) for n in needs))) if needs and starts and \
        max(float(n.get("t") or 0) for n in needs) > 0 else 1.0

    def win(w: int):
        if w not in clock:
            return None
        a = clock[w]
        later = [x for x in starts if x > a + 0.05]
        return a, (later[0] if later else a + 4.0)
    try:
        for r in json.loads((job / "real_stills.json").read_text(encoding="utf-8")):
            w_ = win(int(r.get("w", -1)))
            if w_ and Path(r["path"]).exists() and S.relevant_pick(r["path"]):
                out.append((w_[0], w_[1], r["path"]))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        for r in json.loads((job / "youtube" / "clips.json").read_text(encoding="utf-8")):
            if Path(r["path"]).exists():
                t = float(r.get("t") or 0) * (k if runtime > 0 else 1.0)
                out.append((t, t + float(r.get("dur") or 3.0), r["path"]))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return sorted(out)


def _media_dur(src: str) -> float:
    if Path(src).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        return 0.0
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                       capture_output=True, text=True, timeout=60)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _frame_of(src: str, at: float, dest: Path) -> Path:
    if Path(src).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        return Path(src)
    if not dest.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, at):.2f}", "-i", str(src), "-frames:v", "1",
                        "-q:v", "2", str(dest)], capture_output=True, timeout=120)
    return dest


def transitions(job: Path, pl: dict, comps: list, pal: dict, total: float, log, want: int = 5) -> list:
    """[(comp-like dict, out, spec, need render, (spec path, out, stamp))]: 0.8 s comps on the boundaries between two
    different pictures of the film (A's picture -> a background wipe -> B's), away from compositions and blocked
    scenes. Rendered in the same batch as the compositions.
    OFF unless the look asks (cfg transitions: true) — R5, Cuba v4: a transition is drawn from the pictures PLANNED
    either side of a cut, the timeline then moves its shots (footage-first, the pace step) and the wipe shows a
    picture that is not there, or one shown again seconds later (Castro + Khrushchev at 50 s and 55 s), and a
    0.8 s wipe was held 4.9 s when its neighbour moved away."""
    if (pl.get("cfg") or {}).get("transitions") is not True:
        return []
    pics = _pictures(job)
    busy = [(float(c["t0"]) - 0.6, float(c["t1"]) + 0.6) for c in comps] + \
           [(float(b[0]) - 0.6, float(b[1]) + 0.6) for b in pl.get("blocked") or []]
    cands = []
    for (a0, a1, pa), (b0, b1, pb) in zip(pics, pics[1:]):
        T = round(b0, 3)
        if pa == pb or T < 3.0 or T > total - 2.0 or any(x0 < T < x1 for x0, x1 in busy):
            continue
        cands.append((T, pa, pb))
    if not cands:
        return []
    step = max(1, len(cands) // want)
    picked = cands[::step][:want]
    out = []
    tdir = _root(job) / "trans"
    tdir.mkdir(exist_ok=True)
    for i, (T, pa, pb) in enumerate(picked):
        fa = _frame_of(pa, max(0.0, _media_dur(pa) - 0.15), tdir / f"a_{i}.jpg")   # A's last picture, B's first
        fb = _frame_of(pb, 0.5, tdir / f"b_{i}.jpg")
        if not (Path(fa).exists() and Path(fb).exists()):
            continue
        D_ = 0.8
        spec = {"duration": D_, "seed": 500 + i, "packs": ["r06"], "images": {"a": {"src": str(fa)}, "b": {"src": str(fb)}},
                "camera": [{"t": 0, "x": 0, "y": 0, "d": 0, "zoom": 1}],
                "timeline": [{"skill": "diorama_scene", "t": 0, "dur": D_, "plate": "a", "subject": None, "occluder": None,
                              "particles": None, "plate_z": 1.6, "plate_dof": 0.0, "fade_in": 0, "push": 0.05, "drift": 30,
                              "grade": "none"},
                             {"skill": "bg_swap_wipe", "t": 0.18, "dur": 0.5, "plate_b": "b"}],
                "post": {"grade": [{"t": 0, "preset": "none"}], "vignette": 0.25, "grain": 0.03}}
        sp = tdir / f"trans_{i:02d}.json"
        sp.write_text(json.dumps(spec, indent=1), encoding="utf-8")
        out_p = Path(job) / "motion" / f"xedit_t{i:02d}_transition.mp4"
        stamp = hashlib.sha1((json.dumps(spec, sort_keys=True) + VERSION).encode()).hexdigest()[:16]
        c = {"k": f"t{i}", "beat": "transition", "t0": round(T - 0.3, 3), "t1": round(T - 0.3 + D_, 3)}
        out.append((c, out_p, spec, not _fresh(out_p, stamp), (sp, out_p, stamp)))
    if out:
        log(f"  xedit: {len(out)} transition comp(s) planned at " + ", ".join(f"{c['t0']:.1f}s" for c, *_ in out))
    return out


# ── the engine's door (SCENE_DLCS) ─────────────────────────────────────────────────────────────────────────────────
def _bite_spans(job: Path) -> list:
    """R6: the primary-source clips own their seconds (soundbites.json) — no composition is planned over them (v6: the
    U-2 composition and the PAGES marker were planned into the sound-up's 3 s and the timeline then swapped them,
    putting the marker's brush 5 s before its words)."""
    try:
        rows = json.loads((Path(job) / "soundbites.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [(round(float(r["t"]), 3), round(float(r["t"]) + float(r["dur"]), 3), "a primary-source clip")
            for r in rows if isinstance(r, dict) and r.get("t") is not None and r.get("dur")]


def _blocked(segs: list) -> list:
    out = []
    for s, p, d in segs:
        name = Path(str(p)).name
        if name.startswith(PROTECTED):
            kind = name.split("_")[0] if "_" in name else name
            out.append((round(float(s), 3), round(float(s) + float(d), 3), {"map": "a map", "headline": "a real page",
                        "spot": "a photo scene", "moment": "a moment", "threed": "a 3D scene"}.get(kind, f"a {kind} scene")))
    return out


PERSON_ASK = """A PERSON INTRO: the narration names [NAME] at word w[WI] ("[LINE]") and the film has never shown
them. Write ONE composition with the template [TPL] on these words (w0 <= [WI] <= w1, w0 >= [W0], w1 <= [W1]): its
photo slot is an asset {"kind": "person", "name": "[NAME]"} (the engine fills it with their verified real
photograph), its name / tag slot is the name as the narration says it. Return the same JSON format with exactly one
composition."""


# R10 (Robin 10-16: "každou minutu aspoň něco", "intro musí být nejlepší … nejvíc ty efekty"): a Czech film shipped with
# NO composition on screen — every one was dropped (inflected words, pictures not found) or lost its seconds to the
# satellite zoom, and nothing counted what was left. cover() now guarantees the cold open and every minute.
INTRO_S = float(os.environ.get("XEDIT_INTRO_S") or 20.0)       # the cold open: compositions win their seconds here
INTRO_MIN = max(0, int(os.environ.get("XEDIT_INTRO_MIN") or 3))  # ... and it holds at least this many
INTRO_SFX_BOOST = float(os.environ.get("XEDIT_INTRO_SFX_DB") or 5.0)  # the cold open's effects, dB over the rest
#                                                                       (TRAILER / SCORE; ESSAY: soundplan.XEDIT intro_db)
_PER_MIN_ENV = str(os.environ.get("XEDIT_PER_MIN") or "auto").strip().lower()
PER_MIN = 1 if _PER_MIN_ENV == "auto" else max(0, int(_PER_MIN_ENV))  # at least this many in every minute (auto: below)


def per_minute(total: float) -> int:
    """R10 (Robin 10-16 "dal si tam málo těch kreseb"): a short film is edited densely — one composition every ~20 s
    up to 10 minutes, every ~30 s up to 20, one a minute beyond; XEDIT_PER_MIN fixes the number."""
    if _PER_MIN_ENV != "auto":
        return PER_MIN
    return 3 if total <= 600 else 2 if total <= 1200 else 1
INTRO_YIELD = ("map_", "headline_", "strip_", "tilt_", "press_", "spot_", "objects_", "moment_", "match_", "textcut_",
               "vox_", "arch_") + REGULAR      # scenes that give way to a composition in the cold open (never a
#                                                primary-source clip, a 3D scene, the opening, a title or a chapter card)

INTRO_ASK = """THE COLD OPEN — the creator's rule: "the intro must be the best part of the film: the coolest edit, the
most effects, everything". Words w[W0]-w[W1] ("[LINE]") are the free seconds of the opening ([WHY]); they decide whether
the viewer stays. Design ONE composition inside them (w0 >= [W0], w1 <= [W1]) — the most striking the library has:
FIRST CHOICE a WHOLE COLD-OPEN SEQUENCE when one fits these words and the pictures the film has (dossier.x_r05_teaser:
an evidence desk of labelled prints -> torn onto the face -> ink floods it into a map with the route -> the decoded
words; dossier.x_r04_teaser: a detail of the portrait -> the face fractures with the year and the question -> the
front page flies in; casefile.x_case_open, intel.x_case_intro, gallery.x_number_portal, cobra.x_person_open,
gambit.x_when_who, meta.x_list_face_glitch, pages.x_day_of, roster.list_intro, heads.verdict_triptych) and let it run
its full length; else the boldest opener for these words (a portrait reveal, a person rising in with the date and the
name, a number counting up). REAL pictures only: the people the narration names (their verified photos), the thing
the words name, or the film's own footage at these seconds ({"kind": "place", "footage": true, "query": "..."}).
Motion from the first frame, in the film's own brand. Fill EVERY slot from the spoken words (short titles, 1-2 words a
line). Return the same JSON format with exactly one composition."""

_OPENER = re.compile(r"cold open|opening|teaser|introduc|first meeting|setting the scene|opens? (?:on|a|the)", re.I)


def _pool(kind: str) -> list:
    """R10: library templates of ANY family a cover may use (re-skinned to the film's brand like every composition):
    the cold open takes the openers (whole cold-open sequences, person / place openers), a minute the multi-beat
    replica sequences (x_*)."""
    try:
        from xedit.library import expand as LX
        lib = LX.load()
    except Exception:                                            # noqa: BLE001 - the palette's own templates then
        return []
    if kind == "intro":
        return sorted(k for k, v in lib.items()
                      if _OPENER.search(" ".join([str(v.get("title") or ""), str(v.get("use_when") or "")])))
    return sorted(k for k in lib if ".x_" in k)

COVER_ASK = """A WHOLE MINUTE OF THIS FILM HAS NO COMPOSITION ([WHY]) — the viewer needs one here. Design ONE
composition for words w[W0]-w[W1] ("[LINE]") from the ROBUST templates above: the beat these words carry (a name, a
number, a date, a place, a quote) on a REAL picture — what the words name, a person the narration names, or the
film's own footage at these seconds ({"kind": "place", "footage": true, "query": "..."}) — never words on a flat
field. Fill EVERY slot from the spoken words (short titles, 1-2 words a line). Return the same JSON format with
exactly one composition."""


def _cover_spans(job: Path, segs: list) -> tuple:
    """(bites, others): the primary-source clips' seconds, and every other scene's (start, end, file name)."""
    bites = [(float(a), float(b)) for a, b, _w in _bite_spans(job)]
    others = [(float(s_), float(s_) + float(d), Path(str(p_)).name) for s_, p_, d in segs or []
              if Path(str(p_)).name.startswith(PROTECTED) and not Path(str(p_)).name.startswith("xedit_")]
    return bites, others


def _beat_score(sent: dict, intro: bool) -> float:
    """How much a sentence gives a composition to show: digits (a number, a year), names (capitalised words inside
    the sentence), a length of 2-8 s; in the cold open the earliest first."""
    toks = [str(t) for t in sent.get("toks") or []]
    sc = 3.0 * any(re.search(r"\d", t) for t in toks)
    sc += 2.0 * min(3, sum(1 for t in toks[1:] if t[:1].isupper()))
    dur = float(sent.get("t1") or 0) - float(sent.get("t0") or 0)
    sc += 1.0 if 2.0 <= dur <= 8.0 else 0.0
    return sc - (float(sent.get("t0") or 0) / 4.0 if intro else 0.0)


_SURE_STOP = {"ale", "a", "i", "the", "and", "but", "kdy", "když", "kdo", "co", "jak", "ten", "ta", "to", "jeho", "její",
              "jejich", "který", "která", "které", "this", "that", "with", "from", "into", "jako", "pro", "pod", "nad"}


_ADJ_END = re.compile(r"(ská|ský|ské|cká|cký|cké|ní|ný|ná|né|ová|ový|ové|ých|ého|ému|ými|ski|ska|skie|cki|cka|sche|scher|ische|ischer|ian|ese)$",
                      re.I)


def _sure_words(toks: list, max_chars: int = 22) -> list:
    """The words of a sentence worth a paper note: runs of capitalised words inside it (names, places), numbers and
    years, then the longest plain nouns — as the narrator says them, at most `max_chars` characters, at most 3.
    R11 (Robin 10-16, 'Armáda…' 1:32: a tag read "Korejská"): the sentence's first word joins a run only when the
    next word is capitalised too AND it is not a verb-like / adjective-like word; a capitalised ADJECTIVE takes the
    words it belongs to ("Korejská lidová armáda") or is not a note; a lone adjective is never a note."""
    clean = [re.sub(r"^[\"'„“”(]+|[\"'„“”),.;:!?…]+$", "", str(t)) for t in toks]
    runs, run, start = [], [], 0
    for i, w in enumerate(clean):
        cap = bool(w[:1].isupper())
        if cap and i == 0:
            nxt = clean[1] if len(clean) > 1 else ""
            if not (nxt[:1].isupper() and len(w) <= 5 and not _VERB_END.search(w)):
                continue                          # "Rozhodla Korejská…": a sentence's verb is no name
        if cap:
            if not run:
                start = i
            run.append(w)
            continue
        if run:
            runs.append((start, i, run))
            run = []
    if run:
        runs.append((start, len(clean), run))
    out = []
    for _s, end, r in runs:
        if _ADJ_END.search(r[-1]):                # the run ends on an adjective: its noun follows
            j, more = end, []
            while j < len(clean) and len(more) < 3 and clean[j] and clean[j][:1].islower():
                more.append(clean[j])
                j += 1
                if not _ADJ_END.search(more[-1]):
                    break
            if not more or _ADJ_END.search(more[-1]):
                continue
            r = r + more
        out.append(" ".join(r))
    out += [w for w in clean if re.fullmatch(r"\d[\d.,]*", w)]
    out += sorted((w for w in clean if w.isalpha() and len(w) >= 7 and w.lower() not in _SURE_STOP
                   and not _ADJ_END.search(w) and not _VERB_END.search(w)), key=lambda w: -len(w))
    seen, picks = set(), []
    for w in out:
        if w and len(w) <= max_chars and w.lower() not in seen:
            seen.add(w.lower())
            picks.append(w)
    return picks[:3]


_VERB_END = re.compile(r"(la|lo|li|ly|l|al|il|ěl|ovat|uje|ují|ala|ila|ela|ěla|ował|owała|te|en|et)$", re.I)


# (template, picture slot, text slot, min lines, max lines, max chars a line, lines from "phrases" | "notes")
SURE_DEVICES = (
    ("gambit.surveillance", "photo", "tags", 1, 2, 22, "notes"),
    ("casefile.desktop_caption", "picture", "caption", 1, 3, 22, "phrases"),
    ("meta.web_card", "photo", "lines", 1, 3, 24, "phrases"),
    ("gambit.place_window", "photo", "tags", 1, 2, 22, "notes"),
    ("intel.bullet_facts", "place", "lines", 3, 5, 30, "phrases"),
    ("showcase.facts_on_photo", "place", "facts", 2, 4, 30, "phrases"),
    ("showcase.notes_on_photo", "place", "notes", 2, 4, 16, "notes"),
)


def _sentence_need(job: Path, snt: dict) -> str:
    """R11 (Armáda run 6: five sure compositions lost to "only AI plates" — their backplate was searched by the Czech
    sentence, the job's pictures are described in English): the footage step's own English description of what this
    sentence shows (youtube/needs.json "need" / "q"), '' when there is none."""
    try:
        needs = [n for n in json.loads((Path(job) / "youtube" / "needs.json").read_text(encoding="utf-8"))
                 if isinstance(n, dict)]
    except (OSError, ValueError):
        return ""
    t0 = float(snt.get("t0") or 0.0)
    best = min(needs, key=lambda n: abs(float(n.get("t") or 0.0) - t0), default=None)
    if not best or abs(float(best.get("t") or 0.0) - t0) > 8.0:
        return ""
    return str(best.get("need") or best.get("q") or "")[:90]


def _sure(engine, job: Path, pl: dict, pal: dict, look: dict, snt: dict, words: list, total: float, script: str,
          k: int, blocked: list, log=print):
    """R10: a composition made without the director — the film's own footage at these seconds under paper notes
    of the words the narrator says there (showcase.notes_on_photo), or their phrases typed on (facts_on_photo). Nothing
    to search for and nothing unsaid: the last try of a minute. None when the sentence gives no two notes.
    EDITQ 10-21 (Robin on the ✨ Armáda film: "hnusný samolepky, takový ty rectangles" — 0:18 was this: the narrator's
    fragment "koho Kim Čong-un vede" typed into old desktop windows): a film with a bible keeps its footage instead
    (XEDIT_SURE=1 brings the code-made devices back)."""
    if pal.get("_bible_menu") and os.environ.get("XEDIT_SURE", "") != "1":
        log(f"  xedit: minute at {float(snt.get('t0') or 0):.0f} s keeps its footage — no code-made notes in a film with "
            f"an edit language (XEDIT_SURE=1: as before)")
        return None
    from xedit import director as D
    toks = [str(t) for t in snt.get("toks") or []]
    w0, w1 = int(snt["h0"]), int(snt["h1"])
    phrases = [x.strip(" ,.;:!?…") for x in re.split(r"[,;:–-]\s", " ".join(toks)) if x.strip(" ,.;:!?…")]
    bg = {"kind": "place", "footage": True, "query": _sentence_need(job, snt) or " ".join(toks)[:80]}
    notes = _sure_words(toks)
    used = D.used_of(pl.get("compositions") or [])
    tpls = D.lib_templates(pal)
    raw = None
    # R11 (Robin 10-16: six paper-note stickers in one film): the sure composition rotates through the code-buildable
    # devices of every family (a footage frame + the spoken words), the least used first, the paper notes last
    opts = []
    for tid, ph, tx, lo, hi, mx, src in SURE_DEVICES:
        lines = [x for x in (phrases if src == "phrases" else notes) if len(x) <= mx][:hi]   # what the device holds
        if tid not in tpls or len(lines) < lo:
            continue
        if D._variety([{"template": tid}], used, [])[1]:
            continue
        opts.append((used.get(tid, 0), (sum(map(ord, tid)) + k) % 7, tid, ph, tx, lines))
    if opts:
        _n, _r, tid, ph, tx, lines = sorted(opts)[0]
        raw = {"template": tid, "slots": {ph: "bg", tx: list(lines)}}
    if raw is None:
        return None
    raw.update(w0=w0, w1=w1, beat="cover", why="the minute's sure composition", assets={"bg": bg})
    ctx = {"words": words, "pal": pal, "range": (max(0, w0 - 2), min(len(words), w1 + 3)), "total": total,
           "blocked": blocked, "spoken": D.spoken_set(script), "k": k,
           "people": {str(n).strip().lower() for n in ((pl.get("inventory") or {}).get("people") or {})}}
    norm, probs = D.validate(raw, ctx)
    if not norm or norm.get("fatal"):
        log(f"  xedit cover: sure composition at {float(snt.get('t0') or 0):.0f} s not valid ({'; '.join(probs)[:120]})")
        return None
    norm["nodes"] = [n for n in norm.get("nodes") or [] if not n.get("_bad")]
    D.resolve_assets(engine, job, [norm], look or {}, log)
    norm = D._drop_unresolved(norm, log)
    if norm:
        norm.update(k=k, sure=True)
    return norm


def _purge_ai_only(job: Path, log=print) -> int:
    """R10: compositions planned before the rule whose every picture is an AI plate (text over a blurred smoke plate)
    leave the plan — the cover designs real ones for their minutes. Returns how many left."""
    from xedit import director as D
    pf = _root(Path(job)) / "plan.json"
    try:
        pl = json.loads(pf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    bad = [c for c in pl.get("compositions") or [] if D._ai_only(c)]
    if not bad:
        return 0
    pl["compositions"] = [c for c in pl["compositions"] if c not in bad]
    pl.setdefault("dropped", []).extend({"k": c["k"], "beat": c.get("beat"), "why": ["only AI plates"]} for c in bad)
    pf.write_text(json.dumps(pl, indent=1, ensure_ascii=False), encoding="utf-8")
    log(f"  xedit: {len(bad)} composition(s) without a real picture left out — "
        + ", ".join(f"{float(c['t0']):.0f}s {c.get('template')}" for c in bad))
    return len(bad)


def cover(job: Path, engine, look: dict, log=print, segs: list = None, intro_only: bool = False) -> list:
    """R10: the cold open (the first INTRO_S seconds) is designed — compositions on 75 % of it or INTRO_MIN of them,
    each planned on the opening's free seconds from ANY family's openers (whole cold-open sequences such as
    dossier.x_r05_teaser first) — and every minute of the film holds at least PER_MIN compositions (its strongest
    sentence: a name, a number, a date; the palette's templates + every family's replica sequences). Counted on what
    can actually be placed: a composition over a primary-source clip, or over another scene outside the cold open, is
    left out by add_to_timeline, so it does not count. At most 4 cold-open calls, two tries a minute and 2 Claude
    calls a minute in all. Runs at stage 2 (nothing else on screen yet) and again at stage 3 (the other scenes known).
    XEDIT_COVER=0 turns it off. intro_only (10-23, past XEDIT's time budget): the cold open only, no Claude design of a
    minute (d3, XEDIT_CEILING_MINUTES: a minute still takes its spare or one made in code; =0: no minute). A minute
    takes a SPARE of its own first (S3-07: planned, validated and sourced, kept out only by the cap) before any Claude
    call. Returns the new ks."""
    from xedit import director as D
    job = Path(job)
    pf = _root(job) / "plan.json"
    try:
        pl = json.loads(pf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if engine is None or not isinstance(pl.get("compositions"), list):
        return []
    sents, words, total, script = D.timed(job)
    total = float(pl.get("total") or total or 0.0)
    if total < 20.0:
        return []
    pmin = per_minute(total)
    budget = (2 + 2 * pmin) * int(-(-total // 60.0)) + 8         # the gates drop about half: room for retries
    if int(pl.get("cover_calls") or 0) >= budget:
        return []
    bites, others = _cover_spans(job, segs)
    comps = pl["compositions"]
    # what this film has taught: the templates its gates passed (prefer them, with other pictures) and the ones they
    # dropped when a cover asked for them (never again in this film)
    present = {int(c["k"]) for c in comps}
    added = {str(k): str(t) for k, t in (pl.get("cover_added") or {}).items()}
    on_t = {str(c.get("template")) for c in comps if c.get("template")}
    # a template that failed here AND has nothing on screen in this film (one that also passed here stays offered)
    failed = sorted((set(pl.get("cover_failed") or []) | {t for k, t in added.items() if int(k) not in present and t})
                    - on_t)
    pl["cover_failed"] = failed
    no_spare = set(failed) | {str(t) for t in pl.get("gate_failed") or []}   # S3-07: no spare of a template dropped here
    passed = sorted(on_t)
    proven = ("\nTHIS FILM SO FAR: templates that passed the quality check here — " + (", ".join(passed) or "none yet")
              + " (prefer one of them, with another picture and other words)"
              + (f"; templates the check dropped here — {', '.join(failed)} (never use them)" if failed else "") + ".")

    def free_of(a, b, intro):
        if any(a < y + 0.2 and x < b + 0.2 for x, y in bites):
            return False
        return not any(a < y + 0.2 and x < b + 0.2 and not (intro and n.startswith(INTRO_YIELD)) for x, y, n in others)

    def placed():
        return [c for c in comps if free_of(float(c["t0"]), float(c["t1"]), float(c["t0"]) < INTRO_S)]

    needs = []
    on = placed()
    pal = pl.get("palette") or {}
    nk = max([int(c["k"]) for c in comps] or [-1]) + 1
    new_ks = []
    win = min(INTRO_S, total)
    if INTRO_MIN and not pl.get("dossier_tried") and not any(c.get("intro") == "dossier" for c in comps):
        pl["dossier_tried"] = True                               # R10: the DOSSIER cold open over a plan made before it
        try:
            from xedit import dossier_open
            from xedit import variety as V
            from xedit import assets as _A
            with _A.cold_open():                                 # d3: its people past 60 % too (XEDIT_CEILING)
                got = dossier_open.build(engine, job, pl.get("title") or "", pal, look, log,
                                         avoid=V.openers_before(V.channel_of(job), pl.get("title") or ""),
                                         exclude=sorted(t for t in no_spare if t))   # a gate-failed opener: the next one
        except Exception as e:                                   # noqa: BLE001
            log(f"  xedit dossier cold open: skipped — {type(e).__name__}: {str(e)[:120]}")
            got = []
        if got and free_of(float(got[0]["t0"]), float(got[0]["t1"]), True):
            new = dict(got[0], k=nk, fill=True, cover="intro")
            gone = [c for c in comps if float(c["t0"]) < float(new["t1"]) - 0.3]
            comps[:] = [c for c in comps if c not in gone] + [new]
            pl.setdefault("cover_added", {})[str(nk)] = str(new.get("template") or "")
            new_ks.append(nk)
            nk += 1
            log(f"  xedit cover: the DOSSIER cold open {float(new['t0']):.1f}-{float(new['t1']):.1f} s"
                + (f" replaces {', '.join(str(c.get('template')) for c in gone)}" if gone else ""))
    if INTRO_MIN:                                                # the cold open first: designed, dense, any family
        pal_i = dict(pal, extra_templates=[t for t in _pool("intro") if t not in failed])
        tried = {}
        if os.environ.get("XEDIT_CAP_SPREAD", "1") != "0":     # S3-07: the cold open's own spares first, no Claude call
            for sp in sorted((x for x in pl.get("spares") or [] if isinstance(x, dict) and float(x["t0"]) < win
                              and str(x.get("template")) not in no_spare), key=lambda x: float(x["t0"])):
                spans = [(max(0.0, float(c["t0"])), min(win, float(c["t1"]))) for c in placed() if float(c["t0"]) < win]
                if len(spans) >= INTRO_MIN or sum(max(0.0, y - x) for x, y in spans) >= 0.75 * win:
                    break
                t0, t1 = float(sp["t0"]), float(sp["t1"])
                if not free_of(t0, t1, True) or any(t0 < float(c["t1"]) + 0.6 and float(c["t0"]) - 0.6 < t1
                                                    for c in comps):
                    continue
                new = dict(sp, k=nk, fill=True, cover="intro", spare=True)
                pl["spares"] = [x for x in pl.get("spares") or [] if x is not sp]
                pl.setdefault("cover_added", {})[str(nk)] = str(new.get("template") or "")
                comps.append(new)
                new_ks.append(nk)
                nk += 1
                log(f"  xedit cover: cold open {t0:.1f}-{t1:.1f} s — the spare {new.get('template') or 'composition'} "
                    f"(no Claude call)")
        for _round in range(6):
            if int(pl.get("cover_calls") or 0) >= budget or not D.replan_open(job, engine, log):
                break                                            # (10-21: closed -> the sure cold open below)
            on = placed()
            busy = sorted([(float(c["t0"]), float(c["t1"])) for c in on] + [(x, y) for x, y in bites] +
                          [(x, y) for x, y, n in others if not n.startswith(INTRO_YIELD)])
            spans = [(max(0.0, float(c["t0"])), min(win, float(c["t1"]))) for c in on if float(c["t0"]) < win]
            covered = sum(max(0.0, b_ - a_) for a_, b_ in spans)
            if len(spans) >= INTRO_MIN or covered >= 0.75 * win:
                break
            gaps, t = [], 0.0
            for x, y in busy:
                if x > t + 0.05:
                    gaps.append((t, min(x, win)))
                t = max(t, y)
                if t >= win:
                    break
            if t < win:
                gaps.append((t, win))
            gaps = [(a_, b_) for a_, b_ in gaps if b_ - a_ >= 3.0 and tried.get(round(a_, 1), 0) < 2]
            if not gaps:
                break
            g0, g1 = gaps[0]
            tried[round(g0, 1)] = tried.get(round(g0, 1), 0) + 1    # a gap is asked twice at most
            ws = [i for i, w in enumerate(words) if float(w["s"]) >= g0 - 0.05 and float(w.get("e") or w["s"]) <= g1 + 0.3]
            if len(ws) < 3:
                continue
            blocked = [(x, y, "a primary-source clip") for x, y in bites] + \
                [(x, y, "another scene") for x, y, n in others if not n.startswith(INTRO_YIELD)] + \
                [(float(c["t0"]) + 0.25, float(c["t1"]) - 0.25, "another composition") for c in comps]
            synth = {"k": nk, "w0": ws[0], "w1": ws[-1], "t0": g0, "t1": g1, "nodes": [], "template": "",
                     "beat": "intro"}
            why = f"{covered:.0f} of the first {win:.0f} s designed, {len(spans)} composition(s)"
            pl["cover_calls"] = int(pl.get("cover_calls") or 0) + 1
            try:
                new = D.replace(engine, job, dict(pal_i, _used=D.used_of(comps)), synth, [why], look or {}, blocked, pl.get("title") or "", log,
                                inventory=pl.get("inventory"), robust_only=False,
                                ask=INTRO_ASK.replace("[WHY]", why) + proven)
            except (Exception, SystemExit) as e:                 # noqa: BLE001
                log(f"  xedit cover: cold open {g0:.0f}-{g1:.0f} s — {type(e).__name__}: {str(e)[:120]}")
                new = None
            if new:
                gone = _only_spoken(dict(new, slots=dict(new.get("slots") or {})), words, job)
                if gone:
                    log(f"  xedit cover: cold open — its text is not the narration's ({'; '.join(gone)[:100]})")
                    new = None
            if new and new.get("template") in failed:
                log(f"  xedit cover: cold open — {new.get('template')} was dropped here before")
                new = None
            if new:
                new.update(k=nk, fill=True, cover="intro")
                pl.setdefault("cover_added", {})[str(nk)] = str(new.get("template") or "")
                comps.append(new)
                new_ks.append(nk)
                nk += 1
                log(f"  xedit cover: cold open {float(new['t0']):.1f}-{float(new['t1']):.1f} s — {new.get('template')}")
        on = placed()
        # R10: still thin after the director's tries — sure compositions (footage + the spoken words) on the opening's
        # strongest free sentences, no Claude call
        spans = [(max(0.0, float(c["t0"])), min(win, float(c["t1"]))) for c in on if float(c["t0"]) < win]
        if len(spans) < INTRO_MIN and sum(max(0.0, y - x) for x, y in spans) < 0.75 * win:
            made = 0
            for snt in sorted((x for x in sents if float(x.get("t0") or 0) < win and x.get("h0") is not None),
                              key=lambda x: -_beat_score(x, True)):
                if made >= max(1, INTRO_MIN - len(spans)):
                    break
                t0, t1 = float(snt["t0"]), float(snt["t1"])
                if not free_of(t0, min(t1, t0 + 4.5), True) or any(
                        t0 < float(c["t1"]) + 0.05 and float(c["t0"]) - 0.05 < t1 for c in comps):
                    continue
                blocked = [(x, y, "a primary-source clip") for x, y in bites] + \
                    [(x, y, "another scene") for x, y, n in others if not n.startswith(INTRO_YIELD)] + \
                    [(float(c["t0"]) + 0.25, float(c["t1"]) - 0.25, "another composition") for c in comps]
                try:
                    new = _sure(engine, job, pl, pal, look, snt, words, total, script, nk, blocked, log)
                except (Exception, SystemExit) as e:             # noqa: BLE001
                    log(f"  xedit cover: sure cold open at {t0:.0f} s — {type(e).__name__}: {str(e)[:120]}")
                    new = None
                if new:
                    new.update(fill=True, cover="intro")
                    pl.setdefault("cover_added", {})[str(nk)] = str(new.get("template") or "")
                    comps.append(new)
                    new_ks.append(nk)
                    nk += 1
                    made += 1
                    log(f"  xedit cover: cold open {float(new['t0']):.1f} s — {new.get('template')} (made in code)")
            on = placed()
    m = 0
    # d3 (XEDIT_CEILING): a round past the budget (intro_only) still gives every minute its spare or a composition made
    # in code — no Claude design (Robin: "každou minutu aspoň něco"); XEDIT_CEILING=0 or XEDIT_CEILING_MINUTES=0: the
    # cold open only, as before
    spare_only = intro_only and ceiling_on() and os.environ.get("XEDIT_CEILING_MINUTES", "1") != "0"
    while pmin and (not intro_only or spare_only) and m * 60.0 < total - 20.0:
        a, b = m * 60.0, min(total, (m + 1) * 60.0)
        n = sum(1 for c in on if a <= float(c["t0"]) < b)
        want_n = max(1, round(pmin * (b - a) / 60.0))
        if n < want_n and b - a >= 20.0:
            needs.append((a, b, False, want_n - n, f"{int(a // 60)}:{int(a % 60):02d}-{int(b // 60)}:{int(b % 60):02d} "
                                                   f"has {n} of {want_n}"))
        m += 1
    if needs:
        log(f"  xedit cover: {len(needs)} minute(s) without a composition — " + "; ".join(n[4] for n in needs))
    pal_m = dict(pal, extra_templates=[t for t in _pool("minute") if t not in failed])
    sure = [t for t in passed if t not in failed]                # what this film's gates have already passed
    for a, b, intro, want, why in needs:
        if os.environ.get("XEDIT_CAP_SPREAD", "1") != "0":     # S3-07: the minute's own spares first, no Claude call
            for sp in sorted((x for x in pl.get("spares") or [] if isinstance(x, dict) and a <= float(x["t0"]) < b
                              and str(x.get("template")) not in no_spare), key=lambda x: -float(x.get("_score") or 0.0)):
                if want <= 0:
                    break
                t0, t1 = float(sp["t0"]), float(sp["t1"])
                if not free_of(t0, t1, intro) or any(t0 < float(c["t1"]) + 0.6 and float(c["t0"]) - 0.6 < t1
                                                     for c in comps):
                    continue
                new = dict(sp, k=nk, fill=True, cover="minute", spare=True)
                pl["spares"] = [x for x in pl.get("spares") or [] if x is not sp]
                pl.setdefault("cover_added", {})[str(nk)] = str(new.get("template") or "")
                comps.append(new)
                new_ks.append(nk)
                nk += 1
                want -= 1
                log(f"  xedit cover: minute {t0:.1f} s — the spare {new.get('template') or 'composition'} (no Claude call)")
        cands = [x for x in sents if a <= float(x.get("t0") or 0) < b and float(x.get("t1") or 0) <= b + 4.0
                 and x.get("h0") is not None and x.get("h1") is not None]
        cands.sort(key=lambda x: -_beat_score(x, intro))
        tries = 0
        forced = 0
        for snt in cands:
            if want <= 0 or int(pl.get("cover_calls") or 0) >= budget:
                break
            # R10: the last tries are sure ones (below); 10-21: all of them once this run's re-plans are closed (a
            # streak of failures, the cap, the picture or Claude budget — director.replan_open); d3: and past the
            # time budget (XEDIT_CEILING)
            past = spare_only or ceiling(job, {"beat": "intro" if intro else "cover"}, log)
            use_forced = past or tries >= 2 + (want - 1) or not D.replan_open(job, engine, log)
            if use_forced and forced >= 3:
                break
            t0, t1 = float(snt["t0"]), float(snt["t1"])
            if not free_of(t0, min(t1, t0 + 4.5), intro):
                continue
            if any(t0 < float(c["t1"]) + (0.05 if intro else 0.6) and float(c["t0"]) - (0.05 if intro else 0.6) < t1
                   for c in comps):
                continue
            w0, w1 = int(snt["h0"]), min(int(snt["h1"]), int(snt["h0"]) + 14)
            blocked = [(x, y, "a primary-source clip") for x, y in bites] + \
                [(x, y, "another scene") for x, y, n in others if not (intro and n.startswith(INTRO_YIELD))] + \
                [(float(c["t0"]) + (0.25 if intro else 0.0), float(c["t1"]) - (0.25 if intro else 0.0),
                  "another composition") for c in comps]
            synth = {"k": nk, "w0": w0, "w1": w1, "t0": t0, "t1": t1, "nodes": [], "template": "",
                     "beat": "intro" if intro else "cover"}
            ask = (INTRO_ASK if intro else COVER_ASK.replace("[WHY]", why)) + proven
            tries += 1
            if use_forced:                                       # R10: made in code — footage + the spoken words
                forced += 1
                try:
                    new = _sure(engine, job, pl, pal, look, snt, words, total, script, nk, blocked, log)
                except (Exception, SystemExit) as e:             # noqa: BLE001
                    log(f"  xedit cover: sure composition at {t0:.0f} s — {type(e).__name__}: {str(e)[:120]}")
                    new = None
            else:
                pl["cover_calls"] = int(pl.get("cover_calls") or 0) + 1
                try:
                    new = D.replace(engine, job, dict(pal_m, _used=D.used_of(comps)), synth, [why], look or {}, blocked, pl.get("title") or "", log,
                                    inventory=pl.get("inventory"), robust_only=False, ask=ask)
                except (Exception, SystemExit) as e:             # noqa: BLE001 - the next sentence
                    log(f"  xedit cover: {t0:.0f} s — {type(e).__name__}: {str(e)[:120]}")
                    new = None
            if new:
                gone = _only_spoken(dict(new, slots=dict(new.get("slots") or {})), words, job)
                if gone:
                    log(f"  xedit cover: {t0:.0f} s — its text is not the narration's ({'; '.join(gone)[:100]})")
                    new = None
            if new and new.get("template") in failed:
                log(f"  xedit cover: {t0:.0f} s — {new.get('template')} was dropped here before")
                new = None
            if new:
                new.update(k=nk, fill=True, cover="intro" if intro else "minute")
                pl.setdefault("cover_added", {})[str(nk)] = str(new.get("template") or "")
                comps.append(new)
                new_ks.append(nk)
                nk += 1
                want -= 1
                log(f"  xedit cover: {'cold open' if intro else 'minute'} {float(new['t0']):.1f} s — "
                    f"{new.get('template') or '+'.join(n_['skill'] for n_ in new.get('nodes') or [])}")
    if not new_ks and not needs:
        if failed:
            pf.write_text(json.dumps(pl, indent=1, ensure_ascii=False), encoding="utf-8")
        return []
    pl["compositions"] = sorted(comps, key=lambda c: float(c["t0"]))
    pf.write_text(json.dumps(pl, indent=1, ensure_ascii=False), encoding="utf-8")
    return new_ks


STRICT_FILL = """
SECOND TRY: use ONLY a template whose catalog line says "sourcing: nothing to search for", and copy every on-screen
word EXACTLY as the narration writes it (its numbers and times as written, e.g. "1:23", never "01:23")."""


def top_up(job: Path, engine, look: dict, log=print, max_n: int = 8) -> list:
    """R7 (Chernobyl v7: 85 s of footage for ~125 s of footage slots; the timeline held one still 15-20 s): once the
    footage is known, every stretch of >= 5 s whose sentences have no clip, no verified photo and no composition gets
    ONE composition designed for its words (director.FILL: picture-free templates first — nothing to search, ~1 s of
    render per second on BLUEPRINT), > 11 s stretches two. Once per plan (plan.json "topup"); returns the new ks.
    d3: what XEDIT_CEILING held back in an earlier pass (plan.json "topup_left" / "topup_people_left": no spare, no
    composition made in code) is designed by the next pass that has time."""
    from xedit import director as D
    from xedit import stills as S
    job = Path(job)
    pf = _root(job) / "plan.json"
    try:
        pl = json.loads(pf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if engine is None or not pl.get("compositions"):
        return []
    again = pl.get("topup") is not None                         # d3: only what an earlier pass's ceiling held back
    held_parts = [[float(x[0]), float(x[1])] for x in pl.get("topup_left") or [] if isinstance(x, list) and len(x) >= 2]
    held_people = [str(n) for n in pl.get("topup_people_left") or []]
    if again and (not (held_parts or held_people) or ceiling(job)):
        return []                                                # done once — or still past the budget: they wait
    sents, words, total, script = D.timed(job)
    if again:                                    # d3: the held stretches, as long as nothing else covers them now
        spans = [(float(c["t0"]), float(c["t1"])) for c in pl["compositions"]] + \
            [(float(b[0]), float(b[1])) for b in pl.get("blocked") or [] if len(b) >= 2]
        parts = [[a, b] for a, b in held_parts
                 if b - a - sum(max(0.0, min(b, y) - max(a, x)) for x, y in spans) >= 5.0]
        if parts or held_people:
            log(f"  xedit top-up: designing what the time budget held back earlier — "
                + ", ".join([f"{a:.0f}-{b:.0f}s" for a, b in parts] + held_people))
    else:
        clock = S._sentence_clock(job)
        starts = sorted(((int(w), float(t)) for w, t in clock.items() if float(t) >= 0), key=lambda x: x[1])
        # what each sentence can SHOW (v7d: a sentence with one 4 s clip counted as covered and its 18 s held one photo
        # 12 s): its clips' real footage (<= CAP each), ~2.4 s per verified photo, the compositions / scenes on it
        try:
            secs = {k: float(v) for k, v in
                    json.loads((job / "footage_seconds.json").read_text(encoding="utf-8")).items()}
        except (OSError, ValueError, AttributeError):
            secs = {}
        got, seen = {}, []
        for name, per in (("youtube/clips.json", None), ("real_stills.json", 2.4), ("xedit/sentence_stills.json", 2.4)):
            try:
                rows = json.loads((job / name).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                rows = []
            for r in rows if isinstance(rows, list) else []:
                if not isinstance(r, dict) or not Path(str(r.get("path") or "")).exists():
                    continue
                if per:                                  # the same picture found for several sentences counts once
                    try:
                        if any(S._same(str(r["path"]), q) for q in seen):
                            continue
                    except Exception:                    # noqa: BLE001 - counted then
                        pass
                    seen.append(str(r["path"]))
                v = per if per else min(4.0, secs.get(Path(str(r["path"])).name) or float(r.get("dur") or 0))
                got[int(r.get("w", -1))] = got.get(int(r.get("w", -1)), 0.0) + float(v)
        spans = [(float(c["t0"]), float(c["t1"])) for c in pl["compositions"]] + \
            [(float(b[0]), float(b[1])) for b in pl.get("blocked") or [] if len(b) >= 2]
        thin = []
        for i, (w, t0) in enumerate(starts):
            t1 = starts[i + 1][1] if i + 1 < len(starts) else float(total or t0)
            if t1 - t0 < 0.8:
                continue
            cov = got.get(w, 0.0) + sum(max(0.0, min(t1, b) - max(t0, a)) for a, b in spans)
            if t1 - t0 - cov < 1.0:
                continue
            thin.append([t0, t1, t1 - t0 - min(cov, t1 - t0)])
        win = []                                  # runs of short sentences each a little short add up (v7d: 49-67 s,
        for a, b, d in thin:                      # 1.3-2.7 s missing in each of 5 sentences = one photo held 12 s)
            if win and a - win[-1][1] < 0.6:
                win[-1][1] = b
                win[-1][2] += d
            else:
                win.append([a, b, d])
        parts = []
        for a, b, d in win:
            if d < 5.0:
                continue
            if b - a > 11.0:
                m = (a + b) / 2.0
                parts += [[a, m], [m, b]]
            else:
                parts.append([a, b])
        parts = sorted(parts, key=lambda x: x[0] - x[1])[:max_n]
        pl["topup"] = [[round(a, 2), round(b, 2)] for a, b in parts]
        if parts:
            log(f"  xedit top-up: {len(parts)} stretch(es) with nothing to show — " +
                ", ".join(f"{a:.0f}-{b:.0f}s" for a, b in sorted(parts)))
    pal = pl.get("palette") or {}
    nk = max(int(c["k"]) for c in pl["compositions"]) + 1
    new_ks = []
    # R8 PERSON = REAL FACE: every person the narration names (with a verified photo) gets a person intro at the
    # sentence that first names them — the playbook's person_intro template for this look, the photo slot filled
    # with their real photograph — unless a composition already sits on that sentence
    try:
        pb, _meta = D.playbook()
        tpls = D.lib_templates(pal)
        grp = D.look_group(pal, tpls)
        pi = [t for t in (((pb.get("beats") or {}).get("person_intro") or {}).get("rank") or {}).get(grp) or []
              if t in tpls]
    except Exception:                                            # noqa: BLE001
        pi = []
    people = [n for n, r in ((pl.get("inventory") or {}).get("people") or {}).items() if r.get("photo")]
    if again:
        people = [n for n in held_people if n in people]
    left_parts, left_people = [], []
    for i_p, name in enumerate(people if pi else []):
        if not D.replan_open(job, engine, log):                  # 10-21: this run's re-plans are closed
            break
        if ceiling(job, log=log):                                # d3: past the budget no person intro is designed —
            left_people = people[i_p:]                           # the next pass with time designs them
            break
        sur = name.split()[-1].lower()
        wi = next((k for k, w in enumerate(words) if sur in str(w["w"]).lower()), None)
        if wi is None:
            continue
        a = float(words[wi]["s"])
        if any(float(c["t0"]) - 0.5 <= a <= float(c["t1"]) + 0.5 for c in pl["compositions"]):
            continue
        ws = [k for k in range(max(0, wi - 6), min(len(words), wi + 10))]
        blocked = [(float(b_[0]), float(b_[1]), str(b_[2]) if len(b_) > 2 else "another scene")
                   for b_ in pl.get("blocked") or [] if len(b_) >= 2] + \
            [(float(c["t0"]), float(c["t1"]), "another composition") for c in pl["compositions"]]
        synth = {"k": nk, "w0": ws[0], "w1": ws[-1], "t0": float(words[ws[0]]["s"]),
                 "t1": float(words[ws[-1]].get("e") or words[ws[-1]]["s"]), "nodes": [], "beat": "person_intro",
                 "template": ""}
        ask = PERSON_ASK.replace("[NAME]", name).replace("[TPL]", pi[0]).replace("[WI]", str(wi))
        try:
            new = D.replace(engine, job, dict(pal, _used=D.used_of(pl["compositions"])), synth, [f"{name} is named here and never shown"], look or {}, blocked,
                            pl.get("title") or "", log, inventory=pl.get("inventory"), robust_only=True, ask=ask)
        except (Exception, SystemExit) as e:                     # noqa: BLE001
            log(f"  xedit person intro: {name} — {type(e).__name__}: {str(e)[:100]}")
            new = None
        if new:
            new["k"] = nk
            new["fill"] = True
            pl["compositions"].append(new)
            new_ks.append(nk)
            nk += 1
            log(f"  xedit person intro: {name} at {float(new['t0']):.1f} s ({new.get('template')})")
    for a, b in sorted(parts):
        ws = [i for i, w in enumerate(words) if float(w["s"]) >= a + 0.15 and float(w.get("e") or w["s"]) <= b - 0.05]
        if len(ws) < 3:
            continue
        blocked = [(float(b_[0]), float(b_[1]), str(b_[2]) if len(b_) > 2 else "another scene")
                   for b_ in pl.get("blocked") or [] if len(b_) >= 2] + \
            [(float(c["t0"]), float(c["t1"]), "another composition") for c in pl["compositions"]]
        synth = {"k": nk, "w0": ws[0], "w1": ws[-1], "t0": a, "t1": b, "nodes": [], "beat": "fill", "template": ""}
        new, why = None, [f"{b - a:.0f} s of one held picture"]
        closed = not D.replan_open(job, engine, log)
        held = not closed and ceiling(job, synth, log)
        if closed or held:
            # 10-21: this run's re-plans are closed — the stretch's longest sentence gets a sure composition (its own
            # footage + the spoken words, made in code, no Claude) instead of nothing; d3: so it is past the budget
            snts = sorted((x for x in sents if x.get("h0") is not None and x.get("h1") is not None
                           and float(x.get("t0") or 0) < b and a < float(x.get("t1") or 0)),
                          key=lambda x: -(min(b, float(x["t1"])) - max(a, float(x["t0"]))))
            try:
                new = _sure(engine, job, pl, pal, look, snts[0], words, total, script, nk, blocked, log) if snts else None
            except (Exception, SystemExit) as e:                 # noqa: BLE001 - that stretch stays as it is
                log(f"  xedit top-up: {a:.0f}-{b:.0f}s — {type(e).__name__}: {str(e)[:120]}")
                new = None
            if new:
                new.update(k=nk, fill=True)
                pl["compositions"].append(new)
                new_ks.append(nk)
                nk += 1
                log(f"  xedit top-up: {a:.0f}-{b:.0f}s — {new.get('template')} (made in code)")
            elif held:                                           # d3: nothing made in code (a bible film: no sure
                left_parts.append([round(a, 2), round(b, 2)])    # composition) — the next pass with time designs it
            continue
        for ask in (D.FILL, D.FILL + STRICT_FILL):              # a second ask when the first cannot be drawn
            try:
                new = D.replace(engine, job, dict(pal, _used=D.used_of(pl["compositions"])), synth, why, look or {}, blocked, pl.get("title") or "", log,
                                inventory=pl.get("inventory"), robust_only=True, ask=ask)
            except (Exception, SystemExit) as e:                 # noqa: BLE001 - that stretch stays as it is
                log(f"  xedit top-up: {a:.0f}-{b:.0f}s — {type(e).__name__}: {str(e)[:120]}")
                new = None
            if new:
                gone = _only_spoken(dict(new, slots=dict(new.get("slots") or {})), words, job)
                if not gone:
                    break
                log(f"  xedit top-up: {a:.0f}-{b:.0f}s — its text is not the narration's ({'; '.join(gone)[:100]})")
                why = why + [f"the last try showed words the narration never says: {'; '.join(gone)[:120]}"]
                new = None
        if new:
            new["k"] = nk
            new["fill"] = True
            pl["compositions"].append(new)
            new_ks.append(nk)
            nk += 1
    for key, left in (("topup_left", left_parts), ("topup_people_left", left_people)):
        if left:
            pl[key] = left
        else:
            pl.pop(key, None)
    if left_parts or left_people:
        log(f"  xedit top-up: {len(left_parts) + len(left_people)} held back by the time budget — the next pass with "
            f"time designs them")
    pl["compositions"] = sorted(pl["compositions"], key=lambda c: float(c["t0"]))
    pf.write_text(json.dumps(pl, indent=1, ensure_ascii=False), encoding="utf-8")
    return new_ks


def _same_look(look: dict, old: dict) -> bool:
    """The plan on disk was made for this look (R8: the look's own family failed the frame gates and the plan's
    family was chosen again — the same look)."""
    cp = P.cfg_of(look).get("palette")
    return not isinstance(cp, dict) or (old.get("palette") or {}).get("family") == cp.get("family") or \
        (P._gate_rates().get(str(cp.get("family")), 0.0) > 0.20 and "R8:" in str((old.get("palette") or {}).get("why")))


def ahead_begin(job, style: str, engine, log=None) -> bool:
    """S3-04, on the thread that starts the plan BEFORE it starts (make_video._xedit_ahead): True when XEDIT's plan is
    to be made ahead — and then this run's clock is already set (a fresh one, re-plans a blind stage-2 pass closed open
    again) and off (clock_off), so stage 3's join (stage3 -> clock_on) can never come before it and leave the clock
    off for the rest of the run. False: nothing to plan ahead (XEDIT off for the look, a plan for this look is there),
    or the per-call clock (XEDIT_PLAN_PARALLEL needs XEDIT_CLOCK=footage: a fresh per-call budget after the join
    would not count the plan's time at all) — add_to_timeline plans in its turn, as before."""
    look = (((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}) if engine else {}
    if engine is not None and not enabled(look):
        return False
    log = log or getattr(engine, "log", print)
    job = Path(job)
    pf = _root(job) / "plan.json"
    try:
        old = json.loads(pf.read_text(encoding="utf-8")) if pf.exists() else {}
    except (OSError, ValueError):
        old = {}
    if old.get("compositions") and _same_look(look, old):
        return False                                             # add_to_timeline keeps this plan anyway
    if not shared_clock():
        log("  xedit: not planned beside the other scenes — XEDIT_PLAN_PARALLEL needs XEDIT_CLOCK=footage; planned "
            "in its turn")
        return False
    from xedit import director as D
    with _CLOCK_LOCK:
        _CLOCK.pop(str(job), None)
    D.reopen_blind(job, log)
    b = start_clock(job, D.timed(job)[2])
    clock_off(job, "planned beside the other scenes")
    log(f"  xedit: planned beside the maps, pages and photo scenes (XEDIT_PLAN_PARALLEL)"
        + (f" — time budget {b / 60:.1f} min, counted once stage 3 waits for it" if b > 0 else ""))
    return True


def plan_ahead(job, style: str, engine, blocked: list, log=None, begun: bool = False) -> dict:
    """S3-04 (night plan 10-23, XEDIT_PLAN_PARALLEL=1): the XEDIT plan (Claude + pictures; no drawing, the one browser
    lane stays with the other scenes) made in a thread while stage 3 draws the maps, real pages and photo scenes.
    Concorde: XEDIT's setup + director + pictures + repairs (558 s) started only after those had drawn (549 s).
    blocked = the seconds the other scenes will hold as their plans say (director.json's maps, the scenes already on
    the timeline) — pages and photo scenes are left out: they can give way in the cold open and to a minute's only
    composition, and most planned ones never reach the screen (Concorde: 38 planned headlines, 2 drawn). Off the clock
    until stage 3 waits for it (clock_on). add_to_timeline then finds the compositions (_ahead_fix sets the real
    seconds) and only gates, draws and places them. begun: ahead_begin already ran on the starting thread (it must,
    when stage 3 can join at once). Returns the plan ({} when there was nothing to plan)."""
    look = (((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}) if engine else {}
    log = log or getattr(engine, "log", print)
    job = Path(job)
    if not begun and not ahead_begin(job, style, engine, log):
        return {}
    pf = _root(job) / "plan.json"
    res = plan(job, look, engine, list(blocked or []) + _bite_spans(job), log=log)
    try:
        pl = json.loads(pf.read_text(encoding="utf-8"))
        pl["ahead"] = True
        pf.write_text(json.dumps(pl, indent=1, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError):
        pass
    return res


def _ahead_fix(job: Path, segs: list, blocked: list, log, keep_ahead: bool = False) -> int:
    """S3-04: a plan made beside the other scenes, now that their real seconds are known — the real spans become the
    plan's own (re-plans, top-up and cover read them), and a composition that can never be placed (on a
    primary-source clip, or on a scene that never gives way: an opening, a title or chapter card, a 3D scene) leaves
    BEFORE it is drawn. One on a map / page / photo scene stays: it may still take the cold open or a minute's only
    place (add_to_timeline). Returns how many left. keep_ahead (f1_stage3, the bank drawing at stage 3's scene step:
    the maps / pages / photos are not placed yet): the plan stays "made ahead", so add_to_timeline fixes it once more
    with the real seconds."""
    pf = _root(job) / "plan.json"
    try:
        pl = json.loads(pf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    bites = [(b0, b1) for b0, b1, what in blocked if what == "a primary-source clip"]
    hard = [(float(sg[0]), float(sg[0]) + float(sg[2])) for sg in segs or []
            if Path(str(sg[1])).name.startswith(PROTECTED) and not Path(str(sg[1])).name.startswith(INTRO_YIELD)
            and not Path(str(sg[1])).name.startswith("xedit_")]
    gone = []
    for c in pl.get("compositions") or []:                       # > 1 s on it: no trim of a flat end saves it
        a, b = float(c["t0"]), float(c["t1"])
        if any(min(b, y) - max(a, x) > 1.0 for x, y in bites + hard):
            gone.append(c)
    pl["compositions"] = [c for c in pl.get("compositions") or [] if c not in gone]
    pl.setdefault("dropped", []).extend({"k": c["k"], "beat": c.get("beat"),
                                         "why": ["planned ahead: another scene holds these seconds"]} for c in gone)
    pl["blocked"] = [list(x) for x in blocked]
    if not keep_ahead:
        pl.pop("ahead", None)
    pf.write_text(json.dumps(pl, indent=1, ensure_ascii=False), encoding="utf-8")
    if gone:
        log(f"  xedit: {len(gone)} composition(s) planned ahead left out before drawing — another scene holds their "
            f"seconds (" + ", ".join(f"{float(c['t0']):.0f}s" for c in gone) + ")")
    return len(gone)


# ── e5 10-24: XEDIT_EARLY_AT=bank — the plan made BESIDE the footage step ─────────────────────────────────────────────
# Tonight's fresh run (q7mb, "The Man Who Sold the Eiffel Tower Twice", XEDIT_EARLY_AT=footage + XEDIT_PLAN_PARALLEL):
# the stage-2 pass only sourced the people (155 s); stage 3 planned the film from scratch beside the maps and headlines
# (1485 s, hurried at 900 s by XEDIT_EARLY_MAX_S), the video waited 426 s for it and then 371 s for the gates and the
# drawing; 13 compositions (65 s) reached the screen and no cold open. No composition KIND needs footage — only the
# picture finder tries the film's own footage first (director.footage_first). With XEDIT_EARLY_AT=bank:
#   - bank_begin (make_video._prewarm_then_bank: right after the director's scene plan, the look final, the voice words
#     in) starts a thread that plans the whole film — cold open, bible, the director's parts and repairs — and sources
#     its picture bank (people, cut-outs, named photos, documents, props, pages) while the footage is still cut; what
#     waits for the footage takes a stand-in (director.resolve_assets, c["bank_wait"]);
#   - its own limits: the hidden stretch XEDIT_BANK_MAX_S (default 2400 s instead of XEDIT_EARLY_MAX_S' 1500; past 60 %
#     no new web search or AI picture, as everywhere) and XEDIT_BANK_VISION picture checks (assets.bank_phase); the
#     shared clock is off — the video waits for the footage, not for XEDIT;
#   - once stage 2's pictures are FINAL (bank_release: make_video at stage 3's entry — after the footage step, the
#     short-footage re-plan of director.json and the real stills; tonight those came 48 s and 227 s after the footage
#     step's end) finish_pending re-reads the seconds the maps hold, sources the waiting pictures and the plates for
#     real on a fresh hidden stretch, runs the checks that drop a composition on what came back, re-plans a failed one
#     ONCE (director.replace: its words and intent, robust templates; else its minute's spare; a waiting photo that
#     came back empty never becomes the footage frame beside it — director.bank_lost), and the top-up of the stretches
#     with nothing to show is designed (XEDIT_BANK_TOPUP, default on) — measured again at stage 3 after the gates;
#     none of these re-plans counts towards the streak that closes stage 3's re-plans (director.streak_aside);
#   - stage 3 joins the thread (make_video._xedit_ahead / _xedit_join — the shared clock counts from there),
#     _ahead_fix sets the real seconds, and add_to_timeline only gates, draws, covers empty minutes and the cold open;
#   - a run that ends, fails or has no stage-3 XEDIT step stops the thread (bank_cancel; a daemon thread: an exit
#     never waits for it).
# Nothing is drawn before stage 3 (one brand kit: the look is final at stage2.look_join; the browser stays with the
# other scenes); a stand-in is never drawn (render). XEDIT_EARLY_AT unset / prewarm / footage: none of this runs.
_BANKS: dict = {}                       # {job: {"run", "fut", "ready", "stop", "t"}} — this run's bank thread
BANK_WORKERS = int(os.environ.get("XEDIT_BANK_WORKERS") or 6)   # the footage pass: plates / requests side by side


def bank_on() -> bool:
    return str(os.environ.get("XEDIT_EARLY_AT") or "").strip().lower() == "bank"


def bank_max_s() -> float:
    """XEDIT_BANK_MAX_S: the longest one hidden bank stretch may run before hurry() (the plan beside the footage, then
    the footage pass, each its own); 0 = no limit."""
    try:
        return float(os.environ.get("XEDIT_BANK_MAX_S") or 2400.0)
    except ValueError:
        return 2400.0


def _event(engine, job, name: str, **kw) -> None:
    try:
        fn = getattr(engine, "_speed_event", None)
        if fn is not None:
            fn(name, job, **kw)
    except Exception:                                            # noqa: BLE001 - a measurement only
        pass


def _timed_step(engine, name: str, job):
    try:
        fn = getattr(engine, "_timed", None)
        return fn(name, job) if fn is not None else contextlib.nullcontext()
    except Exception:                                            # noqa: BLE001
        return contextlib.nullcontext()


def _bank_rec(job):
    """This run's bank record for `job` (a dict), or None."""
    got = _BANKS.get(str(Path(job)))
    if not isinstance(got, dict) or got.get("run") != _run_id(job):
        return None
    return got


def bank_future(job):
    """The bank thread this run started for `job` (stage 3 joins it), or None."""
    rec = _bank_rec(job)
    return rec["fut"] if rec else None


def bank_release(job, why: str = "") -> bool:
    """e5: stage 2's pictures are final — director.json after the short-footage re-plan, real_stills.json, the footage
    (make_video: at stage 3's entry; _xedit_join once more before it waits) — the bank's footage pass may start. True
    when this run's bank was waiting for it."""
    rec = _bank_rec(job)
    if rec is None or rec["ready"].is_set():
        return False
    rec["why"] = why or "stage 2's pictures are final"
    rec["ready"].set()
    return True


def bank_cancel(job=None, why: str = "", log=None) -> int:
    """e5: the bank thread(s) stop at their next step — `job`'s, or (None) every one of this process still running: the
    run ended or failed before stage 3 joined, or stage 3 has no XEDIT step. Nothing the bank planned is drawn;
    plan.json keeps what it made (bank_pending: a later pass finishes it, add_to_timeline). Returns how many."""
    n = 0
    for key, rec in list(_BANKS.items()):
        if not isinstance(rec, dict) or (job is not None and key != str(Path(job))):
            continue
        if rec["fut"].done() or rec["stop"].is_set():
            continue
        rec["why_stop"] = why or "the run ended"
        rec["stop"].set()
        rec["ready"].set()                                       # a thread waiting for stage 2 wakes up and stops
        n += 1
        if log:
            log(f"  xedit bank: stopped — {rec['why_stop']}")
    return n


def _stopped(rec) -> bool:
    return isinstance(rec, dict) and rec["stop"].is_set()


def _bank_blocked(job, engine) -> list:
    """The seconds the bank's compositions keep off: the primary-source clips and the director's maps (director.json),
    as S3-04 reads them."""
    out = list(_bite_spans(Path(job)))
    try:
        if engine is not None and hasattr(engine, "_director_map_spans"):
            out += list(engine._director_map_spans(Path(job)) or [])
    except Exception:                                            # noqa: BLE001
        pass
    return out


def bank_begin(job, style: str, engine, footage=None, log=None):
    """XEDIT_EARLY_AT=bank: start the plan + picture bank beside the footage step (`footage`: its future). Returns the
    thread's future — or None (XEDIT off for the look, no shared clock, a plan for this look is already there, no voice
    words yet): make_video then does what XEDIT_EARLY_AT=footage does."""
    look = (((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}) if engine else {}
    if engine is not None and not enabled(look):
        return None
    log = log or getattr(engine, "log", print)
    job = Path(job)
    if not shared_clock() or not _critical():
        log("  xedit: no picture bank beside the footage — XEDIT_EARLY_AT=bank needs XEDIT_CLOCK=footage (with "
            "XEDIT_CLOCK_CRITICAL on); planned once the footage is in instead")
        return None
    pf = _root(job) / "plan.json"
    try:
        old = json.loads(pf.read_text(encoding="utf-8")) if pf.exists() else {}
    except (OSError, ValueError):
        old = {}
    if old.get("compositions") and _same_look(look, old) and not old.get("bank_pending") and \
            not any(c.get("bank_wait") for c in old.get("compositions") or [] if isinstance(c, dict)):
        return None                                              # stage 3 keeps the plan made for this look
    from xedit import director as D
    try:
        total = float(D.timed(job)[2])
    except Exception as e:                                       # noqa: BLE001 - no words yet: stage 3 plans
        log(f"  xedit: no picture bank beside the footage — {type(e).__name__}: {str(e)[:120]}")
        return None
    with _CLOCK_LOCK:
        _CLOCK.pop(str(job), None)
    b = start_clock(job, total)
    clock_off(job, "the plan and its picture bank beside the footage step")
    with _CLOCK_LOCK:
        c = _CLOCK.get(str(job))
        if isinstance(c, dict):
            c["early_max"] = bank_max_s()
    blocked = _bank_blocked(job, engine)                         # the director's maps (director.json), as S3-04 does
    import threading
    from concurrent.futures import Future
    rec = {"run": _run_id(job), "fut": Future(), "ready": threading.Event(), "stop": threading.Event(),
           "t": time.time(), "scenes": threading.Event()}
    fut = rec["fut"]

    def thread():
        if not fut.set_running_or_notify_cancel():
            return
        try:
            fut.set_result(bank_run(job, look, engine, blocked, footage, log, rec=rec))
        except BaseException as e:                               # noqa: BLE001 - _xedit_join logs it
            fut.set_exception(e)
    _BANKS[str(job)] = rec
    # a daemon thread: a run that fails before stage 3 joins never keeps the process alive for it (bank_cancel stops
    # it at its next step)
    threading.Thread(target=thread, name="xedit_bank", daemon=True).start()
    log("  xedit: planned with its picture bank beside the footage step (XEDIT_EARLY_AT=bank)"
        + (f" — time budget {b / 60:.1f} min, counted once stage 3 waits for it" if b > 0 else ""))
    return fut


def _fresh_stretch(job) -> None:
    """e5: the footage pass of the bank is its own hidden stretch (hurry's limit counts from here)."""
    with _CLOCK_LOCK:
        c = _CLOCK.get(str(Path(job)))
        if isinstance(c, dict) and c.get("hidden"):
            _tick(c)
            c["off0"] = c["off_s"]


def _bank_mark(job) -> tuple:
    """plan.json after the bank's plan: made ahead (stage 3's _ahead_fix sets the real seconds) and, while anything
    waits for the footage, bank_pending. (compositions, waiting ones)."""
    pf = _root(Path(job)) / "plan.json"
    pl = json.loads(pf.read_text(encoding="utf-8"))
    comps = [c for c in pl.get("compositions") or [] if isinstance(c, dict)]
    waiting = [c for c in comps + [s for s in pl.get("spares") or [] if isinstance(s, dict)] if c.get("bank_wait")]
    pl["ahead"] = True
    if waiting:
        pl["bank_pending"] = True
    pl["bank"] = {"planned": time.strftime("%Y-%m-%d %H:%M:%S"), "waiting": len(waiting)}
    pf.write_text(json.dumps(pl, indent=1, ensure_ascii=False), encoding="utf-8")
    return len(comps), sum(1 for c in comps if [a for a in c.get("bank_wait") or [] if a != "_footage"])


def _bank_discard(job, log) -> None:
    """A bank plan that broke half way: stand-ins must never reach stage 3 — it plans the film from scratch."""
    pf = _root(Path(job)) / "plan.json"
    try:
        pl = json.loads(pf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if pl.get("bank_pending") or any(isinstance(c, dict) and c.get("bank_wait")
                                     for c in (pl.get("compositions") or []) + (pl.get("spares") or [])):
        pf.unlink(missing_ok=True)
        log("  xedit bank: its half-made plan is put aside — stage 3 plans the film")


def bank_salvage(job, log=print) -> int:
    """e5: the footage pass failed for good (at stage 3, add_to_timeline): a composition that waited only for its
    footage plate and never shows it keeps going without one (as when a plate is not found); one that waited for a
    picture it shows is left out (never a stand-in on screen) — the cover serves its minute. Returns how many were
    left out."""
    pf = _root(Path(job)) / "plan.json"
    try:
        pl = json.loads(pf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    keep, gone = [], []
    for c in pl.get("compositions") or []:
        if not isinstance(c, dict):
            continue
        ids = list(c.get("bank_wait") or []) + [a for a, r in (c.get("recs") or {}).items()
                                                 if isinstance(r, dict) and r.get("bank_wait")]
        if not ids:
            keep.append(c)
        elif set(ids) <= {"_footage"} and not _uses(c, "_footage"):
            c.pop("bank_wait", None)
            (c.get("recs") or {}).pop("_footage", None)
            keep.append(c)
        else:
            gone.append({"k": c.get("k"), "beat": c.get("beat"),
                         "why": ["planned beside the footage: its pictures never came (the footage pass failed)"]})
    pl["compositions"] = keep
    pl["spares"] = [s for s in pl.get("spares") or [] if isinstance(s, dict) and not s.get("bank_wait") and
                    not any(isinstance(r, dict) and r.get("bank_wait") for r in (s.get("recs") or {}).values())]
    pl.setdefault("dropped", []).extend(gone)
    pl.pop("bank_pending", None)
    pf.write_text(json.dumps(pl, indent=1, ensure_ascii=False), encoding="utf-8")
    log(f"  xedit bank: {len(keep)} composition(s) kept without the footage pass, {len(gone)} left out (they waited "
        f"for pictures from the footage)")
    return len(gone)


def _wait_footage(job: Path, footage, since: float) -> None:
    """Until the footage step is done: its future, else youtube/supply.json / a clips.json written since the bank began
    (XEDIT_BANK_WAIT_S at most, default 3 h)."""
    if footage is not None:
        try:
            footage.result()
        except BaseException:                                    # noqa: BLE001 - make_video handles the step's failure
            pass
        return
    end = time.time() + float(os.environ.get("XEDIT_BANK_WAIT_S") or 10800)
    ydir = Path(job) / "youtube"
    while time.time() < end:
        try:
            if (ydir / "supply.json").exists() or (ydir / "clips.json").stat().st_mtime >= since:
                return
        except OSError:
            pass
        time.sleep(5)


def _wait_ready(job: Path, footage, since: float, rec) -> bool:
    """e5: until stage 2's pictures are final (bank_release) — not only the footage step's future: after it the
    short-footage re-plan rewrites director.json and the real stills are found (tonight +48 s / +227 s), and the pool,
    the plates and the top-up read them. XEDIT_BANK_WAIT_S at most (default 3 h). Without a record (called on its own):
    the footage step, as before. False: the bank was stopped (bank_cancel)."""
    if rec is None:
        _wait_footage(job, footage, since)
        return True
    if footage is not None:
        while not footage.done() and not _stopped(rec):
            try:
                footage.result(timeout=5)
            except BaseException:                                # noqa: BLE001 - a timeout, or make_video's to handle
                pass
    end = time.time() + float(os.environ.get("XEDIT_BANK_WAIT_S") or 10800)
    while not rec["ready"].is_set() and time.time() < end:
        rec["ready"].wait(5)
    return not _stopped(rec)


def bank_run(job, look: dict, engine, blocked: list, footage=None, log=print, rec=None) -> dict:
    """The bank thread: the plan beside the footage (assets.bank_phase: stand-ins for what waits for it), then — once
    stage 2's pictures are final (bank_release) — finish_pending and the top-up. Returns the plan ({} when it failed
    or was stopped: stage 3 plans / finishes it)."""
    from xedit import assets as A
    from xedit import director as D
    job = Path(job)
    t0 = time.time()
    try:
        with _timed_step(engine, "xedit_bank.plan", job), A.bank_phase(job):
            plan(job, look, engine, list(blocked or []), log=log)
        n, w = _bank_mark(job)
        log(f"xedit bank: {n} composition(s) planned beside the footage step in {time.time() - t0:.0f} s — {w} of them "
            f"wait for the footage's pictures (every one for its plate)")
        _event(engine, job, "xedit_bank_plan", s=round(time.time() - t0, 1), comps=n, waiting=w)
    except (Exception, SystemExit) as e:                         # noqa: BLE001 - stage 3 plans it then
        log(f"  xedit bank: the plan beside the footage failed — {type(e).__name__}: {str(e)[:160]}; stage 3 plans it")
        _bank_discard(job, log)
        clock_pause(job)
        return {}
    tw = time.time()
    if not _wait_ready(job, footage, t0, rec):
        log("  xedit bank: stopped before the footage pass — " + str((rec or {}).get("why_stop") or "the run ended"))
        clock_pause(job)
        return {}
    log(f"  xedit bank: the footage and stage 2's pictures are in ({time.time() - tw:.0f} s after the plan) — the "
        f"compositions waiting for them get their pictures now")
    _fresh_stretch(job)
    res = {}
    try:
        with _timed_step(engine, "xedit_bank.footage", job):
            with D.streak_aside(job):
                res = finish_pending(engine, job, look, log)
            if os.environ.get("XEDIT_BANK_TOPUP", "1") != "0" and os.environ.get("XEDIT_TOPUP", "1") != "0" and \
                    (job / "footage_seconds.json").exists() and res.get("compositions") and not hurry(job) and \
                    not _stopped(rec):
                try:                              # R8: modern clips / stills out BEFORE the stretches are measured
                    if not (_root(job) / "era_banned.json").exists():
                        from xedit import stills as _S
                        _S.era_scan(job, log)
                except (Exception, SystemExit) as e:             # noqa: BLE001
                    log(f"  era gate (XEDIT bank): skipped — {type(e).__name__}: {str(e)[:120]}")
                t_up = time.time()
                try:
                    with D.streak_aside(job):
                        new = top_up(job, engine, look, log)
                    res = _topup_again(job, len(new or []), log) or res
                except (Exception, SystemExit) as e:             # noqa: BLE001 - stage 3's top-up then
                    log(f"  xedit bank top-up: skipped — {type(e).__name__}: {str(e)[:160]}")
                    _topup_again(job, 0, log)
                _own(rec, t_up)                                  # f1_stage3: what XEDIT_STAGE3_S is for (bank_own_s)
        _event(engine, job, "xedit_bank_footage", s=round(time.time() - tw, 1))
        if bank_draw_on() and res.get("compositions") and not _stopped(rec):
            _bank_draw(job, engine, look, log, rec)
    except (Exception, SystemExit) as e:                         # noqa: BLE001 - add_to_timeline finishes it
        log(f"  xedit bank: the footage pass failed — {type(e).__name__}: {str(e)[:160]}; stage 3 finishes it")
    finally:
        clock_pause(job)                                         # nothing counts until stage 3 joins
    return res


# f1_stage3 10-24 (XEDIT_BANK_DRAW=1; default OFF — a second browser lane beside stage 3's maps / pages / photo scenes:
# one bench on the 16-GB Mac first): the bank thread gates (the stills look, its re-plans) and draws its compositions
# itself once its footage pass and top-up are done, instead of stage 3 doing it after the join — the look is final
# (stage2.look_join, one brand kit), and every Chromium start still passes motion's memory gate (this render's quota,
# memory level, swap) and XEDIT's machine lock. MEASURED on q7c: the join's 304 s after the wait were 74 s of stills
# gate, 157 s of drawing and the cover; they run beside the other scenes only where the bank ends before them (q7c's
# bank was the critical path: there it gains nothing). Stage 3 then finds every composition fresh and gated (stamps,
# c["gate"]) and opens no browser for them; its top-up and cover go on as before. It waits for stage 3's scene step
# (bank_scenes: stage 3's own graphics are drawn by then), never draws a stand-in (render), and a failure leaves the
# drawing to stage 3. Review 10-24, before it may be turned on:
#   - _ahead_fix first, on the segments stage 3's scene step began with (the opening, title and chapter cards, the 3D
#     scenes are there) and the director's maps (_bank_blocked): a composition on seconds that never give way leaves
#     BEFORE its look and drawing; the plan stays "made ahead" — add_to_timeline fixes it again with the real seconds;
#   - a stopped bank (bank_cancel: the run ended, the Stop button, XEDIT never ran) stops drawing at the next step —
#     render's stop: before the machine, every gate round and every batch (BankStopped; nothing written);
#   - the gate's re-plans get a whole hidden stretch of their own (_fresh_stretch: XEDIT_BANK_MAX_S), not what is left
#     of the footage pass' — a late bank never drops a failure stage 3 would have re-planned (once stage 3 waits, its
#     XEDIT_STAGE3_S minimum holds as everywhere).
def bank_draw_on() -> bool:
    return os.environ.get("XEDIT_BANK_DRAW", "0") == "1"


def bank_scenes(job, segs: list = None) -> bool:
    """f1_stage3: stage 3's scene step begins (make_video._with_scene_dlcs) with `segs` — XEDIT_BANK_DRAW may draw from
    here. True when this run's bank waited for it."""
    rec = _bank_rec(job)
    ev = (rec or {}).get("scenes")
    if ev is None or ev.is_set():
        return False
    if segs is not None:
        rec["segs"] = [tuple(sg) for sg in segs]
    ev.set()
    return True


def _own(rec, t0: float) -> None:
    """f1_stage3: the bank spent t0..now on what stage 3's XEDIT_STAGE3_S minimum is for (its top-up, its gates and
    drawing) — bank_own_s."""
    if isinstance(rec, dict):
        rec.setdefault("own", []).append((float(t0), time.time()))


def bank_own_s(job, t0: float, t1: float) -> float:
    """f1_stage3 (XEDIT_STAGE3_AFTER_WAIT=1): of t0..t1 (the join's wait), the seconds this run's bank spent on its
    top-up / its gates and drawing."""
    rec = _bank_rec(job)
    return sum(max(0.0, min(float(t1), b) - max(float(t0), a)) for a, b in (rec or {}).get("own") or [])


def _bank_draw(job, engine, look: dict, log, rec) -> int:
    """XEDIT_BANK_DRAW: render() in the bank thread once stage 3's scene step began (or the bank is stopped).
    Returns how many compositions it placed (0: stage 3 draws them)."""
    ev = (rec or {}).get("scenes")
    end = time.time() + float(os.environ.get("XEDIT_BANK_WAIT_S") or 10800)
    while ev is not None and not ev.is_set() and not _stopped(rec) and time.time() < end:
        ev.wait(5)
    if _stopped(rec) or (ev is not None and not ev.is_set()):
        return 0
    t0 = time.time()
    try:
        segs = (rec or {}).get("segs")
        if segs is not None:                                     # the seconds that never give way: left out first
            _ahead_fix(job, segs, _blocked(segs) + _bank_blocked(job, engine), log, keep_ahead=True)
        _fresh_stretch(job)                                      # the gate's re-plans: a hidden stretch of their own
        with _timed_step(engine, "xedit_bank.draw", job):
            got = render(job, log=log, engine=engine, look=look, stop=lambda: _stopped(rec))
    except BankStopped as e:
        log(f"  xedit bank: stopped while drawing ({e}) — {str((rec or {}).get('why_stop') or 'the run ended')}")
        return 0
    except (Exception, SystemExit) as e:                         # noqa: BLE001 - stage 3 draws them then
        log(f"  xedit bank: not drawn beside the other scenes — {type(e).__name__}: {str(e)[:160]}; stage 3 draws them")
        return 0
    finally:
        _own(rec, t0)
    log(f"  xedit bank: {len(got)} composition(s) gated and drawn beside the other scenes in {time.time() - t0:.0f} s "
        f"(XEDIT_BANK_DRAW) — stage 3 places them, its top-up and cover go on")
    _event(engine, job, "xedit_bank_draw", s=round(time.time() - t0, 1), n=len(got))
    return len(got)


def _topup_again(job, n: int, log) -> dict:
    """e5: the bank's top-up was measured against the plan BEFORE the gates (tonight they dropped 20 of 34) and the
    seconds the other scenes hold as their plans say — its compositions stay, but "done once" is forgotten
    (plan.json topup / topup_left / topup_people_left), so stage 3's top-up measures again after the gates, against
    the real seconds, and fills only what is still empty. Returns the plan ({} when it cannot be read)."""
    pf = _root(Path(job)) / "plan.json"
    try:
        pl = json.loads(pf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    for key in ("topup", "topup_left", "topup_people_left"):
        pl.pop(key, None)
    pl.setdefault("bank", {})["topup"] = int(n)
    pf.write_text(json.dumps(pl, indent=1, ensure_ascii=False), encoding="utf-8")
    if n:
        log(f"  xedit bank top-up: {n} composition(s) for the stretches with nothing to show — stage 3 measures them "
            f"again after the gates")
    return pl


def _uses(c: dict, aid: str) -> bool:
    """`aid` is put in one of the composition's slots or node params."""
    def walk(o):
        if isinstance(o, str):
            return o == aid
        if isinstance(o, dict):
            return any(walk(v) for v in o.values())
        if isinstance(o, list):
            return any(walk(v) for v in o)
        return False
    return walk(c.get("slots") or {}) or walk(c.get("nodes") or [])


def _new_maps(pl: dict, fresh: list) -> list:
    """e5: [(t0, t1)] the maps in `fresh` (the seconds to keep off now) the plan did not keep off when it was made —
    the short-footage re-plan of director.json adds and moves maps after the bank planned (tonight 62.5->65.5 moved,
    618.6 and 828.6 new)."""
    before = {(round(float(b[0]), 1), round(float(b[1]), 1)) for b in pl.get("blocked") or []
              if isinstance(b, (list, tuple)) and len(b) >= 2}
    return [(float(b[0]), float(b[1])) for b in fresh if len(b) >= 3 and b[2] == "a map"
            and (round(float(b[0]), 1), round(float(b[1]), 1)) not in before]


def _on_new_maps(comps: list, maps: list) -> list:
    """e5: the compositions (out of `comps`) more than 1 s on a map the plan did not know — left out before their
    pictures are sourced (a re-plan keeps their words: the map would still hold them). The cold open keeps its seconds
    (maps give way there), and a minute's only composition stays: the map gives way to it at the timeline (PER_MIN)."""
    if not maps:
        return []
    def on(c):
        a, b = float(c["t0"]), float(c["t1"])
        return a >= INTRO_S and any(min(b, y) - max(a, x) > 1.0 for x, y in maps)
    out = []
    for m in sorted({int(float(c["t0"]) // 60) for c in comps}):
        mine = sorted([c for c in comps if int(float(c["t0"]) // 60) == m], key=lambda c: float(c["t0"]))
        hit = [c for c in mine if on(c)]
        if hit and PER_MIN and len(hit) == len(mine):
            hit = hit[1:]                                        # the minute keeps one: the map gives way to it
        out += hit
    return out


def finish_pending(engine, job, look: dict = None, log=print) -> dict:
    """e5 (XEDIT_EARLY_AT=bank): stage 2's pictures are in — the seconds the maps hold are read again (the short-footage
    re-plan moves and adds maps; a composition on a new one leaves first), every composition the bank planned gets its
    footage plate, every request that waited (director.footage_first) is sourced for real, side by side
    (XEDIT_BANK_WORKERS), and each waiting composition goes through the checks the plan would have run on it with the
    picture there (_drop_unresolved: a missing PLATE / backdrop takes the footage frame; _pictures_ok;
    template_problems; _ai_only). One that fails — or whose waiting photo came back empty in a slot that shows it
    (director.bank_lost: never the footage frame beside it) — is re-planned ONCE: the same words and intent
    (director.replace, robust templates; never a stand-in, never unrelated stock), else it takes its minute's spare,
    else it is dropped (stage 3's cover serves the minute). Returns the plan (plan.json, bank_pending gone)."""
    from xedit import director as D
    job = Path(job)
    pf = _root(job) / "plan.json"
    try:
        pl = json.loads(pf.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not pl.get("bank_pending"):
        return pl
    t0 = time.time()
    from xedit import assets as A
    comps = [c for c in pl.get("compositions") or [] if isinstance(c, dict)]
    spares = [c for c in pl.get("spares") or [] if isinstance(c, dict)]
    fresh = [list(b) for b in _bank_blocked(job, engine)]        # director.json is final now
    moved = _on_new_maps(comps, _new_maps(pl, fresh))
    pl["blocked"] = fresh
    dropped = []
    if moved:
        for c in moved:
            try:
                A.release(c.get("recs") or {}, c.get("t0"))
            except Exception:                                    # noqa: BLE001
                pass
            dropped.append({"k": c["k"], "beat": c.get("beat"),
                            "why": ["planned beside the footage: the short-footage re-plan put a map on these seconds"]})
        comps = [c for c in comps if not any(c is x for x in moved)]
        log(f"  xedit bank: {len(moved)} composition(s) left out — a map the footage's re-plan added holds their "
            f"seconds (" + ", ".join(f"{float(c['t0']):.0f}s" for c in moved) + ")")
    only, check, sel = {}, set(), []
    for c in comps + spares:
        recs = c.setdefault("recs", {})
        ids = list(c.pop("bank_wait", None) or [])
        ids += [a for a, r in recs.items() if isinstance(r, dict) and r.get("bank_wait") and a not in ids]
        if not ids:
            continue                                             # the cold open's own, made with its pictures
        for a in ids:
            if isinstance(recs.get(a), dict) and recs[a].get("bank_wait"):
                recs.pop(a, None)
        only[id(c)] = [a for a in ids if a != "_footage"]
        sel.append(c)
        if only[id(c)] or _uses(c, "_footage"):
            check.add(id(c))
    n_req = sum(len(v) for v in only.values())
    log(f"  xedit bank: {n_req} waiting picture(s) and {len(sel)} footage plate(s) sourced now "
        f"({BANK_WORKERS} side by side)")
    if sel:
        with A.bank_footage(job):                                # no waiting slot takes a frame unchecked
            D.resolve_assets(engine, job, sel, look or {}, log, only=only, workers=BANK_WORKERS)

    def checked(c: dict):
        """(the composition as the plan keeps it, or None; why not)."""
        lost = D.bank_lost(c, only.get(id(c)) or ())
        if lost:                                                 # R6: not the footage frame beside it
            try:
                A.release(c.get("recs") or {}, c.get("t0"))
            except Exception:                                    # noqa: BLE001
                pass
            log(f"  xedit bank: composition {c.get('k')} ({c.get('template')}) — {lost[0][:160]}")
            return None, lost
        c2 = D._drop_unresolved(c, log)
        if not c2 or not c2.get("nodes"):
            return None, ["its pictures could not be found once the footage was in"]
        pp = D.picture_problems(c2)
        if pp:
            try:
                A.release(c2.get("recs") or {}, c2.get("t0"))
            except Exception:                                    # noqa: BLE001
                pass
            log(f"  xedit director: composition {c2.get('k')} ({c2.get('template')}) dropped — {pp[0][:160]}")
            return None, pp
        return c2, []

    keep, failed = [], []
    for c in sorted(comps, key=lambda x: float(x.get("t0") or 0)):
        if id(c) not in check:
            keep.append(c)
            continue
        c2, why = checked(c)
        if c2 is not None:
            keep.append(c2)
        else:
            failed.append((c, why))
    spares2 = []
    for s in spares:
        s2 = s if id(s) not in check else checked(s)[0]
        if s2 is not None:
            spares2.append(s2)
    pl["spares"] = spares2
    pal = pl.get("palette") or {}
    replanned = spared = 0
    if failed:
        from xedit import bible as _BB
        bible = D._bible_of(pal, job)
        used = D.used_of(keep)
        asked = engine is not None and os.environ.get("XEDIT_BANK_REPLAN", "1") != "0" and not hurry(job)

        def one(item):
            c, why = item
            if not asked:
                return c, why, None
            try:
                with A.bank_footage(job):
                    new = D.replace(engine, job, dict(pal, _used=dict(used)), c,
                                    list(why)[:3] + ["planned beside the footage; its pictures were not there once it "
                                                     "was in"],
                                    look or {}, pl.get("blocked") or [], pl.get("title") or "", log,
                                    inventory=pl.get("inventory"), robust_only=True)
            except (Exception, SystemExit) as e:                 # noqa: BLE001 - its spare / the cover then
                log(f"  xedit bank: composition {c.get('k')} not re-planned — {type(e).__name__}: {str(e)[:120]}")
                new = None
            return c, why, new
        pl["compositions"] = keep                                # a spare never lands on a kept composition
        for c, why, new in sorted(_side_by_side(one, failed), key=lambda x: float(x[0].get("t0") or 0)):
            spare = new is None
            if spare:
                new = _spare_for(pl, c, log, "; ".join(why))
            if new is not None:
                new["k"] = c["k"]
                ok, _pr = D._variety([new], D.used_of(keep), keep, bible)      # asked side by side: the film's caps
                clash = bool(bible) and len(_BB.problems(keep + [new], bible)) > len(_BB.problems(keep, bible))
                if ok and not clash:
                    keep.append(new)
                    spared += int(spare)
                    replanned += int(not spare)
                    continue
                log(f"  xedit bank: composition {c.get('k')}'s re-plan repeats a device of the film — left out")
            dropped.append({"k": c["k"], "beat": c.get("beat"), "why": list(why)[:3]})
    keep.sort(key=lambda x: float(x.get("t0") or 0))
    pl["compositions"] = keep
    pl.setdefault("dropped", []).extend(dropped)
    pl.pop("bank_pending", None)
    pl["ahead"] = True
    pl.setdefault("bank", {}).update(footage_s=round(time.time() - t0, 1), checked=len(check), replanned=replanned,
                                     spares=spared, dropped=len(dropped), maps=len(moved))
    try:
        pl["spend"] = A.ledger(job)
        pl["credits"] = A.credits(job)
    except Exception:                                            # noqa: BLE001
        pass
    pf.write_text(json.dumps(pl, indent=1, ensure_ascii=False), encoding="utf-8")
    log(f"xedit bank: footage pass {time.time() - t0:.0f} s — {len(keep)} composition(s) kept, {replanned} re-planned, "
        f"{spared} took their minute's spare, {len(dropped)} dropped ({len(check)} checked with their pictures"
        + (f", {len(moved)} on a new map" if moved else "") + ")")
    return pl


def _spare_first() -> bool:
    """XEDIT_SPARE_FIRST=1: a gate failure takes its minute's spare BEFORE the one Claude re-plan of the director's
    beat (no Claude call, ~10 s instead of ~25 s). Default 0: the re-plan first, as before; the spare only when it gives
    nothing (re-plans closed, the re-plan failed its own checks)."""
    return os.environ.get("XEDIT_SPARE_FIRST", "0") == "1"


def _gate_failed(pl: dict, c: dict) -> None:
    """A composition failed a gate in this film: its template is noted (pl["gate_failed"]) — no spare of it later."""
    t = str(c.get("template") or "")
    if t and t not in (pl.get("gate_failed") or []):
        pl.setdefault("gate_failed", []).append(t)


def _spare_for(pl: dict, c: dict, log, why: str = "") -> dict:
    """S3-07 (XEDIT_CAP_SPREAD): a composition that failed its gate takes the best SPARE of its minute (a composition
    the director planned, validated and gave pictures, kept out only by the cap) — no Claude call, its stills go
    through the same gate. A cold-open composition (t0 < INTRO_S) only takes a cold-open spare. Never a template this
    film's gates or cover already dropped (gate_failed, cover_failed), nor the failed one's own. The spare leaves
    pl["spares"]; None when none fits (another composition on its seconds)."""
    sp = [x for x in pl.get("spares") or [] if isinstance(x, dict) and not x.get("bank_wait")]   # e5: no stand-in
    if not sp or os.environ.get("XEDIT_CAP_SPREAD", "1") == "0":
        return None
    m = int(float(c["t0"]) // 60)
    intro = float(c["t0"]) < INTRO_S
    # a node-based composition has no template: only real templates go into the set (str(None) barred every node spare)
    bad = ({str(t) for t in (pl.get("gate_failed") or []) + (pl.get("cover_failed") or []) if t}
           | ({str(c["template"])} if c.get("template") else set()))
    others = [x for x in pl.get("compositions") or [] if x is not c and x.get("k") != c.get("k")]
    fits = [x for x in sp if int(float(x["t0"]) // 60) == m and (not intro or float(x["t0"]) < INTRO_S)
            and not (x.get("template") and str(x["template"]) in bad)
            and not any(float(x["t0"]) < float(o["t1"]) + 0.5 and float(o["t0"]) < float(x["t1"]) + 0.5 for o in others)]
    if not fits:
        return None
    best = max(fits, key=lambda x: (float(x.get("_score") or 0.0), -float(x["t0"])))
    pl["spares"] = [x for x in sp if x is not best]
    new = dict(best, k=c["k"], replaced=True, spare=True)
    log(f"  xedit: composition {c['k']} ({c.get('beat')}) gives way to the minute's spare at {float(new['t0']):.1f} s "
        f"({new.get('template') or '+'.join(n['skill'] for n in new.get('nodes') or [])}) — no Claude call"
        + (f" [{why[:80]}]" if why else ""))
    return new


def _second_chance(engine, job: Path, pl: dict, pal: dict, c: dict, why: list, look: dict, log) -> dict:
    """A composition that failed a gate: its one re-plan (director.replace, robust templates) — or, S3-07, its
    minute's spare when the re-plan gives nothing (XEDIT_SPARE_FIRST=1: the spare first). Past XEDIT's time budget,
    without an engine, or once re-planned: nothing (the failure is dropped, as on 10-22)."""
    from xedit import director as D
    if engine is None:
        return None
    _gate_failed(pl, c)
    if c.get("replaced") or hurry(job):
        return None
    first = _spare_first()
    new = _spare_for(pl, c, log, "; ".join(why)) if first else None
    if not new:
        new = D.replace(engine, job, dict(pal, _used=D.used_of([x for x in pl.get("compositions") or [] if x is not c])),
                        c, why, look or {}, pl.get("blocked") or [], pl.get("title") or "", log,
                        inventory=pl.get("inventory"), robust_only=True)
    if not new and not first:
        new = _spare_for(pl, c, log, "; ".join(why))
    return new or None


# f1_stage3 10-24 (XEDIT_REPLAN_PAR, default on; =0: one after another, as before): a gate round's failures were
# re-planned one after another — each a Claude call plus the new composition's pictures (q7mb tonight: 9 re-plans in
# the stills gate, 192 s of gate against 74 s for q7c's 37 looks with none; q7c's 21 failures at ~25 s each would be
# ~9 min). They are asked side by side (XEDIT_GATE_PAR at once), each with what the loop gave it: pl["compositions"]
# does not change inside a round (the same _used, blocked seconds, inventory and title); what depends on the order
# stays in it — the template noted failed (_gate_failed) right before that composition's own spare, the spares handed
# out from pl["spares"] in the round's order. Not quite everything (review 10-24): the stills gate writes the whole
# round's record across films (gate_stat) before its first re-plan, where the loop wrote a later composition's only
# after the earlier re-plans — director.weak_templates() may hold back a template the loop would still have offered
# (one record more of the same round). The budget is asked once, before the round: what started in time finishes; the
# re-plan caps (REPLAN_TOTAL, the streaks) and the Claude budget are asked by every call as before, so a round may pass
# one by at most XEDIT_GATE_PAR - 1 calls.
def _replan_par() -> bool:
    return os.environ.get("XEDIT_REPLAN_PAR", "1") != "0" and GATE_PAR > 1


def _second_chances(engine, job: Path, pl: dict, pal: dict, items: list, look: dict, log) -> list:
    """[_second_chance(c, why) for (c, why) in items] — the re-plans side by side (XEDIT_REPLAN_PAR). One item, no
    engine or the switch off: one after another, as before."""
    from xedit import director as D
    if len(items) <= 1 or engine is None or not _replan_par():
        return [_second_chance(engine, job, pl, pal, c, why, look, log) for c, why in items]
    first = _spare_first()
    out, ask = [None] * len(items), []
    for i, (c, why) in enumerate(items):                         # the loop's checks, in its order
        if first:                                                # (XEDIT_SPARE_FIRST: noted, then the spare first)
            _gate_failed(pl, c)
        if c.get("replaced") or hurry(job):
            continue
        new = _spare_for(pl, c, log, "; ".join(why)) if first else None
        if new:
            out[i] = new
        else:
            ask.append(i)

    def one(i):
        c, why = items[i]
        others = [x for x in pl.get("compositions") or [] if x is not c]
        return D.replace(engine, job, dict(pal, _used=D.used_of(others)), c, why, look or {}, pl.get("blocked") or [],
                         pl.get("title") or "", log, inventory=pl.get("inventory"), robust_only=True)
    for i, new in zip(ask, _side_by_side(one, ask)):
        out[i] = new or None
    for i, (c, why) in enumerate(items):                         # in order: noted failed, then its own spare
        _gate_failed(pl, c)
        if i in ask and out[i] is None and not first:
            out[i] = _spare_for(pl, c, log, "; ".join(why))
    return [x or None for x in out]


def add_to_timeline(segs: list, srt: Path, job: Path, style: str, force: bool, workers: int = 1, engine=None) -> list:
    look = (((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}) if engine else {}
    if engine is not None and not enabled(look):
        return segs
    log = getattr(engine, "log", print)
    job = Path(job)
    blocked = _blocked(segs) + _bite_spans(job)
    try:
        pf0 = _root(job) / "plan.json"
        had = bool((json.loads(pf0.read_text(encoding="utf-8")) if pf0.exists() else {}).get("compositions"))
    except (OSError, ValueError, AttributeError):
        had = False
    try:
        from xedit import director as _Dt
        if shared_clock() and not had:
            # S3-02 (d): planned from scratch here (an earlier pass left no composition): a fresh clock, and the
            # re-plans a pass without footage closed ("6 re-plans in a row found no pictures") are open again
            with _CLOCK_LOCK:
                _CLOCK.pop(str(job), None)
            _Dt.reopen_blind(job, log)
        cont = shared_clock() and isinstance(_CLOCK.get(str(job)), dict)
        b = start_clock(job, _Dt.timed(job)[2])
        if cont:
            clock_on(job)                                        # the video waits for XEDIT here, whoever set it off
        if cont and b > 0:
            log(f"  xedit: this run's time budget goes on — {max(0.0, clock_left(job)) / 60:.1f} min left (XEDIT_CLOCK"
                f"=footage)")
        elif b > 0:
            log(f"  xedit: time budget {b / 60:.1f} min (XEDIT_BUDGET_S) — then no more re-plans, top-ups or web searches"
                + (" (a new one for this pass: the plan made before is kept, its top-up and cover go on; XEDIT_CLOCK="
                   "footage: one clock a run)" if had and not force else ""))
        _hide_beside(job, log)                                   # d3: a stage-2 pass beside the footage step
    except Exception:                                            # noqa: BLE001 - no clock then
        pass
    try:
        pf = _root(job) / "plan.json"
        old = json.loads(pf.read_text(encoding="utf-8")) if pf.exists() else {}
        same_look = _same_look(look, old)
        if force or not old.get("compositions") or not same_look:
            plan(job, look, engine, blocked, log=log)
        elif old.get("ahead"):                                   # S3-04: planned beside the other scenes
            if old.get("bank_pending"):                          # e5: the bank's footage pass did not run: now
                try:
                    from xedit import director as _Db
                    with _Db.streak_aside(job):
                        finish_pending(engine, job, look, log)
                except (Exception, SystemExit) as e:             # noqa: BLE001 - never the whole XEDIT step
                    log(f"  xedit bank: the footage pass failed again — {type(e).__name__}: {str(e)[:160]}")
                    bank_salvage(job, log)
            _ahead_fix(job, segs, blocked, log)
        mine = render(job, force=force, log=log, engine=engine, look=look)
        # R7: once the footage is known (footage_seconds.json), the stretches with nothing to show get compositions
        if hurry(job):
            log("  xedit: the time budget is spent — no top-up or cover round; the compositions that passed stay"
                + ("" if os.environ.get("XEDIT_COLD_OPEN_ALWAYS", "1") == "0" else
                   " (the cold open is still designed: XEDIT_COLD_OPEN_ALWAYS)")
                + (" — a minute without one takes its spare or one made in code (XEDIT_CEILING)" if ceiling_on() and
                   os.environ.get("XEDIT_COLD_OPEN_ALWAYS", "1") != "0" and
                   os.environ.get("XEDIT_CEILING_MINUTES", "1") != "0" else ""))
        if os.environ.get("XEDIT_TOPUP", "1") != "0" and (job / "footage_seconds.json").exists() and not hurry(job):
            try:                                  # R8: modern clips / stills out BEFORE the stretches are measured
                if not (_root(job) / "era_banned.json").exists():
                    from xedit import stills as _S
                    _S.era_scan(job, log)
            except (Exception, SystemExit) as e:                 # noqa: BLE001
                log(f"  era gate (XEDIT, before the timeline): skipped — {type(e).__name__}: {str(e)[:120]}")
            try:
                if top_up(job, engine, look, log):
                    mine = render(job, force=False, log=log, engine=engine, look=look)
            except (Exception, SystemExit) as e:                 # noqa: BLE001 - the compositions drawn stay
                log(f"  xedit top-up: skipped — {type(e).__name__}: {str(e)[:160]}")
        try:                                                     # R10: no composition without a real picture
            if _purge_ai_only(job, log):
                mine = render(job, force=False, log=log, engine=engine, look=look)
        except (Exception, SystemExit) as e:                     # noqa: BLE001
            log(f"  xedit: AI-plate check skipped — {type(e).__name__}: {str(e)[:120]}")
        if os.environ.get("XEDIT_COVER", "1") != "0":            # R10: the cold open + one every minute, guaranteed
            for _round in range(2):                              # a second round for what the gates dropped
                intro_only = False
                if hurry(job):
                    # 10-23 (Robin's rule "own cold open per video"; Concorde: the cold open failed in stage 2, stage 3
                    # and base1 — every dossier sequence needs a person, and the spent clock skipped the cover, the
                    # only code that guarantees one): past the budget the cover still designs the COLD OPEN, never the
                    # minutes. XEDIT_COLD_OPEN_ALWAYS=0: no cover round past the budget, as on 10-22.
                    if _round or os.environ.get("XEDIT_COLD_OPEN_ALWAYS", "1") == "0":
                        break
                    intro_only = True
                try:
                    if not cover(job, engine, look, log, segs, intro_only=intro_only):
                        break
                    mine = render(job, force=False, log=log, engine=engine, look=look)
                except (Exception, SystemExit) as e:             # noqa: BLE001 - the compositions drawn stay
                    log(f"  xedit cover: skipped — {type(e).__name__}: {str(e)[:160]}")
                    break
        try:                                                     # 10-21: what the run's re-plans cost / were spared
            from xedit import director as _D
            rs = _D.replan_stats(job)
            if rs["closed"] or rs["skipped"]:
                log(f"  xedit: re-plans this run — {rs['calls']} asked of Claude, {rs['skipped']} not asked"
                    + (f" (closed: {rs['closed']})" if rs["closed"] else ""))
        except Exception:                                        # noqa: BLE001 - a log line
            pass
    except (Exception, SystemExit) as e:                         # noqa: BLE001 - compositions are never worth the video
        log(f"xedit: skipped — {type(e).__name__}: {str(e)[:200]}")
        return segs
    finally:
        clock_pause(job)                                         # d3: nothing counts until the next pass
    ok = []
    bites = [(b0, b1) for b0, b1, what in blocked if what == "a primary-source clip"]
    others = [(b0, b1) for b0, b1, what in blocked if what != "a primary-source clip"]
    yielded = []
    for s, p, d in mine:
        if any(s < b1 + 0.2 and b0 < s + d + 0.2 for b0, b1 in others):
            ys = [sg for sg in segs if Path(str(sg[1])).name.startswith(PROTECTED) and
                  float(sg[0]) < s + d + 0.2 and s < float(sg[0]) + float(sg[2]) + 0.2]
            if s < INTRO_S and ys and all(Path(str(sg[1])).name.startswith(INTRO_YIELD) for sg in ys):
                yielded += [sg for sg in ys if sg not in yielded]     # R10: the cold open is the compositions'
                log(f"  xedit: {Path(p).stem} takes the cold open — "
                    f"{', '.join(Path(str(sg[1])).stem for sg in ys)} give(s) way")
            else:
                log(f"  xedit: {Path(p).stem} left out — another scene is on screen there")
                continue
        ov = max([min(s + d, b1) - max(s, b0) for b0, b1 in bites] or [0.0])
        if ov > 0 and not ("pages" in Path(p).stem and ov <= 0.45):
            # R6: a composition on a primary-source clip's seconds would be moved off its words: left out (a PAGES
            # beat touching one by < 0.45 s moves just behind it, its brush a breath late)
            log(f"  xedit: {Path(p).stem} left out — a primary-source clip plays there")
            continue
        ok.append((s, p, d))
    # R10 (Robin 10-16: "každou minutu aspoň něco"): a minute left without a composition takes back one that lost its
    # seconds to a scene that can give way (a photo scene, a map, a page) — the composition passed the gates already
    if PER_MIN and mine:
        for m in range(int(max([s + d for s, _p, d in mine] or [0]) // 60) + 1):
            if any(m * 60.0 <= s < (m + 1) * 60.0 for s, _p, _d in ok):
                continue
            for s, p, d in sorted(mine, key=lambda x: float(x[0])):
                if not (m * 60.0 <= s < (m + 1) * 60.0) or (s, p, d) in ok:
                    continue
                if any(s < b1 + 0.2 and b0 < s + d + 0.2 for b0, b1 in bites):
                    continue
                ys = [sg for sg in segs if Path(str(sg[1])).name.startswith(PROTECTED) and sg not in yielded and
                      float(sg[0]) < s + d + 0.2 and s < float(sg[0]) + float(sg[2]) + 0.2]
                if ys and all(Path(str(sg[1])).name.startswith(INTRO_YIELD) for sg in ys):
                    yielded += ys
                    ok.append((s, p, d))
                    log(f"  xedit: {Path(p).stem} is minute {m + 1}'s composition — "
                        f"{', '.join(Path(str(sg[1])).stem for sg in ys)} give(s) way")
                    break
    if yielded:
        segs = [sg for sg in segs if sg not in yielded]
    segs = _no_dark_cards(segs, log)
    segs = _no_unspoken_cards(segs, job, log)
    segs = _no_flat_cards(segs, log)
    kept = [(s, p, d) for s, p, d in segs if Path(str(p)).name.startswith(PROTECTED) or
            not any(float(s) < b + e + 0.1 and b < float(s) + float(d) + 0.1 for b, _, e in ok)]
    gone = len(segs) - len(kept)
    log(f"xedit: {len(ok)} composition(s) on screen ({sum(d for _, _, d in ok):.0f} s)"
        + (f", {gone} plain graphic(s) gave way" if gone else "") + " — "
        + ", ".join(f"{s:.1f}s {Path(p).stem.split('_', 2)[-1]}" for s, p, _ in ok))
    return sorted(kept + ok, key=lambda x: float(x[0]))


def _no_unspoken_cards(segs: list, job: Path, log) -> list:
    """ON-SCREEN WORDS ONLY FROM THE NARRATION (R6), held for other modules' plain cards too (R7, Chernobyl v7: a
    docgfx quote card typed "...during a blackout?" where the narrator says "a power cut", and held it 18 s): a doc_*
    card whose text (text / kicker / unit / context / title lines in its .spec.json) has a word the narration never
    says leaves the timeline."""
    from xedit import director as D
    try:
        spoken = D.spoken_set((Path(job) / "script.txt").read_text(encoding="utf-8"))
    except OSError:
        return segs
    out = []
    for s, p, d in segs:
        name = Path(str(p)).name
        if name.startswith("doc_"):
            try:
                it = (json.loads(Path(str(p)).with_suffix(".spec.json").read_text(encoding="utf-8")).get("item") or {})
            except (OSError, ValueError, AttributeError):
                it = {}
            bad = card_unspoken(it, spoken)
            if bad:
                log(f"  xedit: {name} removed — its card shows words the narration never says ({', '.join(bad[:4])})")
                continue
        out.append((s, p, d))
    return out


def card_unspoken(it: dict, spoken: set) -> list:
    """The words of a docgfx card's plan item (its .spec.json "item") the narration never says — the test
    _no_unspoken_cards applies; docgfx asks it BEFORE drawing in an XEDIT look (S3-08, DOCGFX_XEDIT_PRECHECK)."""
    from xedit import director as D
    it = it if isinstance(it, dict) else {}
    texts = [str(it.get(k)) for k in ("text", "kicker", "title", "unit", "context", "label", "quote")
             if isinstance(it.get(k), str) and it.get(k).strip()]
    texts += [str(x) for x in (it.get("lines") or []) if isinstance(x, str)]
    return sorted({w for t_ in texts for w in D.unspoken(t_, spoken)})


def _no_flat_cards(segs: list, log) -> list:
    """R8: another module's plain card (docgfx doc_*, kit_*, scene_*) with an EMPTY frame or TEXT ON A FLAT GROUND
    at 25 / 55 / 85 % of it leaves the timeline (the lead on v7: "text on black / flat colour is the worst")."""
    import tempfile
    from xedit import framegate as FG
    from xedit import gates as G
    out = []
    for s_, p, d in segs:
        name = Path(str(p)).name
        if name.startswith(REGULAR) and Path(str(p)).exists():
            try:
                with tempfile.TemporaryDirectory(prefix="flatcard_") as td:
                    du = G._dur(Path(str(p))) or float(d)
                    fr = G.grab(Path(str(p)), [du * 0.25, du * 0.55, du * 0.85], Path(td))
                    bad = [FG.why(v) for _f, v in FG.check_files(fr) if FG.why(v)]
            except Exception:                                    # noqa: BLE001 - kept when it cannot be read
                bad = []
            if bad:
                log(f"  xedit: {name} removed — {bad[0]}")
                continue
        out.append((s_, p, d))
    return out


def _no_dark_cards(segs: list, log) -> list:
    """TEXT ON BLACK IS BANNED (Robin 10-15): a plain graphic of another module (docgfx doc_*, kit_*, scene_*) whose
    picture is mostly black/empty for >= 0.6 s leaves the timeline — the film's own picture shows instead."""
    from xedit import gates as G
    out = []
    for s, p, d in segs:
        name = Path(str(p)).name
        if name.startswith(REGULAR) and Path(str(p)).exists():
            try:
                sc = G.scan(p)
            except Exception:                                    # noqa: BLE001 - kept when it cannot be read
                sc = {"blank": []}
            if sc.get("blank"):
                log(f"  xedit: {name} removed — a card on a black/empty ground ({sc['blank'][0][0]:.1f}-"
                    f"{sc['blank'][-1][1]:.1f} s): text on black is banned")
                continue
        out.append((s, p, d))
    return out


# ── command line ───────────────────────────────────────────────────────────────────────────────────────────────────
def _engine():
    import make_video as mv
    import motion
    import styles as _st
    _st.load_all()
    _st.apply_to_engine(mv, motion)
    return mv


def _cli_look(job: Path, argv: list) -> dict:
    """The job's look (its style's, or its auto_style.json) with the CLI's --family/--share over it."""
    look = {}
    try:
        st = json.loads((job / "auto_style.json").read_text(encoding="utf-8"))
        look = st.get("look") or {}
    except (OSError, ValueError):
        try:
            name = (job / "style.txt").read_text(encoding="utf-8").strip()
            import styles as _st
            _st.load_all()
            look = (_st.STYLES.get(name) or {}).get("look") or {}
        except (OSError, ValueError):
            look = {}
    look = json.loads(json.dumps(look))
    cfg = P.cfg_of(look) or dict(P.DEFAULT_CFG)
    if "--family" in argv:
        cfg["family"] = argv[argv.index("--family") + 1]
        if (cfg.get("palette") or {}).get("family") not in (None, cfg["family"]):
            cfg.pop("palette", None)
    if "--share" in argv:
        cfg["share"] = float(argv[argv.index("--share") + 1])
    v6 = look.get("v6") if isinstance(look.get("v6"), dict) else ({"all": True} if look.get("v6") is True else {})
    v6["xedit"] = cfg
    look["v6"] = v6
    return look


def stills_sheet(job: Path, out: Path, per: int = 4) -> Path:
    """A contact sheet: `per` frames of every composition (xcomp.stills per spec, one browser at a time)."""
    from PIL import Image
    from xedit import xcomp
    job = Path(job)
    tmp = _root(job) / "stills"
    tmp.mkdir(exist_ok=True)
    frames = []
    for sp in sorted(_root(job).glob("comp_*.json")):
        spec = json.loads(sp.read_text(encoding="utf-8"))
        d = float(spec["duration"])
        ts = [round(d * (i + 0.5) / per, 2) for i in range(per)]
        fd = tmp / sp.stem
        with machine_lock(f"xedit stills {sp.stem}"):
            xcomp.stills(sp, ts, None, frames_dir=fd)
        for t in ts:
            f = fd / f"x_{t:07.3f}.jpg"
            if f.exists():
                frames.append((Image.open(f), f"{sp.stem} {t:.2f}s"))
    return xcomp._sheet(frames, Path(out), cols=per, title=f"XEDIT compositions — {job.name}")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2 or argv[0] not in ("plan", "render", "stills"):
        print(__doc__)
        return 2
    cmd, job = argv[0], Path(argv[1]).expanduser()
    if cmd == "stills":
        print(stills_sheet(job, Path(argv[2]).expanduser() if len(argv) > 2 else _root(job) / "stills.jpg"))
        return 0
    if cmd == "plan":
        mv = _engine()
        look = _cli_look(job, argv)
        mx = int(argv[argv.index("--max") + 1]) if "--max" in argv else 0
        title = argv[argv.index("--title") + 1] if "--title" in argv else ""
        res = plan(job, look, mv, [], log=mv.log, max_n=mx, title=title)
        for c in res["compositions"]:
            print(f"{c['t0']:7.2f}s +{c['t1'] - c['t0']:.2f}  {c['family']:6s} {c['beat']:14s} "
                  + " · ".join(n["skill"] for n in c["nodes"]) + f"   assets: {', '.join(c.get('recs') or {})}")
        print(f"problems: {len(res.get('problems') or [])}; spend: {res.get('spend')}")
        return 0
    segs = render(job, force="--force" in argv)
    for s in segs:
        print(f"{s[0]:7.2f}s +{s[2]:.2f}  {s[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
