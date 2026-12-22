"""threed.py — Frontier 3D: the narration told as real-time 3D scenes (faceless mannequins, real places, film light).

A scene module like maps / headlines / vox: `add_to_timeline(segs, srt, job, style, force, ...)` gets the graphics
timeline and hands it back with the 3D scenes added. The 3D takes the stretches of narration between the other scenes
(graphics, maps, pages) — 80-90 % of a 3D video (v2) — cut at the sentences, so every 3D moment starts and ends on
the words it belongs to. Real footage fills whatever is left, as in every documentary channel.

How one video's 3D is made (v2, 26 Sep 2026 night — Robin on the first test: "terrible, slow, not creative ... fast,
drone shots, FPV, cuts ... the quality check has to notice the water in the room"):
  1. moments: the free stretches of narration, cut into 4-24 s moments at sentence ends (the director splits every
     moment into 2-5 s shots), grouped into sections of ~50 s;
  2. director: ONE Claude Opus call per section writes the shots (director/prompt.md: trailer-grade grammar, money
     shots first; COOKBOOK.md; the engine catalog) — JSON only, no code per video. storyboard.py measures the board
     against the grammar (shot lengths, shots per moment, static cameras, repeats, interiors on the sea, seated figures
     standing, ship path corners, labels in the caption zone) and hands the violations to the review — no extra call;
  3. previews + review: 5 frames of every shot (a motion row: 4 %, 27 %, 50 %, 73 %, 96 % of it) -> contact sheets of
     at most 6 shots -> an Opus review that scores every shot with QUALITY.md, gets the engine's QA, the checks and the
     words under each shot, and rewrites every shot under 8/10 or with a hard fail (it may restructure a moment);
     up to `review_rounds` rounds (3), stopping early when every shot passes;
  4. final render: threed/render.py (three.js in Chromium WITH the GPU, one render at a time on this computer),
     1920x1080 30 fps, then every moment's shots are joined into one clip on the timeline (job/threed/threed_NN.mp4).
Nothing before the final render is ever shown as the video: previews live in job/threed/review/ only.

Settings: the style's `look.threed` — {"share": 0.85, "min_share": 0.8, "max_share": 0.9, "review_rounds": 3,
"sub": 6, "model": "claude-opus-5-6"}. With the Claude Code login every call runs through the `claude` CLI with the
chosen model (the review opens the sheets with its Read tool, like FOLIO) and its token use is counted in
job/threed/usage.json; otherwise Frontier's claude() / claude_vision() with their fallbacks.

    python threed.py check                      # the engine loads on this computer's GPU (writes nothing)
    python threed.py run "<job folder>"         # (re)make the 3D of an existing job whose voice is done
    python threed.py board "<job folder>"       # moments + director + previews/review only (no final render);
                                                # the other scenes' seconds from <job>/threed/segs.json if present
    python threed.py qa "<job folder>"          # a second look at the FINISHED 3D: frames of every final clip on
                                                # contact sheets -> Opus flags cheap / empty / blurry / wrong / badly
                                                # framed shots -> <job>/threed/qa/qa.json (nothing is changed)
    python threed.py redo "<job>" [ids|--from-qa]  # re-direct only those shots' moments with the QA notes, preview,
                                                # final-render, repair-check, re-join their clips and relock; the next
                                                # Frontier run of the job assembles the video with the new clips
"""
import contextlib
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE / "threed"                        # the engine, the renderer and the director (self-contained)
RENDER = ROOT / "render.py"
sys.path.insert(0, str(ROOT / "director"))
import storyboard as SB                       # noqa: E402  (threed/director/storyboard.py)


def _claude_kind(engine, kind: str, job=None):
    """Token diet: `with _claude_kind(engine, "<kind>"):` names the kind of the Claude calls inside (the engine's
    claude_step, which meters them per kind); nothing on an engine without it."""
    cs = getattr(engine, "claude_step", None)
    if isinstance(cs, type):
        try:
            return cs(kind, job=job) if job is not None else cs(kind)
        except Exception:                                    # noqa: BLE001 - naming a call never stops it
            pass
    import contextlib
    return contextlib.nullcontext()


MODEL = os.environ.get("THREED_MODEL", "claude-opus-5-6")
DEFAULTS = {"share": 0.85, "min_share": 0.80, "max_share": 0.90, "review_rounds": 3, "sub": 6, "model": MODEL,
            "moment_min_s": 4.0, "moment_max_s": 24.0, "moment_pref_s": 14.0, "section_s": 50.0,
            "preview_w": 640, "preview_h": 360, "preview_frac": "0.04,0.27,0.5,0.73,0.96", "pass_score": 8.0,
            "sheet_scenes": 6, "verify_last": True, "fill": False, "map_max_s": 0.0,
            "qa_redo": False, "qa_min_severity": 3,   # D2: the post-render QA + redo inside the run (off: threed.py qa/redo)
            "preset": "documentary",                  # autostyle v2: the video's 3D look preset (engine core/presets.js)
            # v3 (fern / NOCTURNE, 4 Oct 2026) — every one inert at its default: archive_share of the picture is kept for
            # real archival on the named people and events (archive_reserve), the cold open's first archive_after_s stay
            # 3D, one archival burst is at most archive_burst_s; edge_fx = fern's flash cut where a 3D clip meets footage
            # (None: on when archive_share > 0); photos = real photos for the archive.* props (photo_pool), at most photos_max
            "archive_share": 0.0, "archive_after_s": 8.0, "archive_burst_s": 14.0, "edge_fx": None,
            "photos": False, "photos_max": 6,
            "films": 0,                               # FILM 2: real newsreel shots for the 3D's screens (film_pool)
            "budget": None}                           # engine v6: "v6" = hook + one set piece per chapter (visual6)
ACCENT = {"share": 0.12, "min_share": 0.08, "max_share": 0.15}   # a look.threed with a preset and no shares: 3D as an accent
MAX_SHARE_FLOOR = 0.08                        # was 0.3: 3D can be a 10-15 % accent in a footage-first video
XF = 0.8                                      # a dissolve (then/now): its cross-fade, made in the assembly
# scenes another module put on its words: 3D never covers them. Plain graphics (docgfx doc_*, kit_*) give way only
# when the 3D would otherwise be under its minimum share.
PROTECTED = ("introcap", "map_", "headline_", "spot_", "objects_", "vox_", "strip_", "tilt_", "match_", "opening",
             "threed_", "arch_")              # arch_: v3 archive_reserve's pseudo-scenes (real archival keeps them)
MIN_RUN_S = 3.0                               # a gap shorter than this stays footage
_LOCK = threading.Lock()
USAGE = {"director": 0, "review": 0, "rounds": 0, "repairs": 0, "in_tokens": 0, "out_tokens": 0, "cache_tokens": 0,
         "cost_usd": 0.0, "in_chars": 0, "out_chars": 0, "calls": []}


# token diet A/B (plan lever 15, default OFF — the 3D quality standard decides): FRONTIER_TOKEN_AB_THREED_SONNET=1 runs
# the 3D director and its reviews on Sonnet 5.5 instead of an Opus model (=<model id>: that model), effort high said
# explicitly on Claude Code; FRONTIER_TOKEN_DIET=0 = off. A style that names a non-Opus model keeps it.
AB_SONNET = "claude-sonnet-5-5"
_AB_SAID: set = set()


def _token_ab(name: str) -> str:
    """A/B lever (make_video._token_ab): OFF unless FRONTIER_TOKEN_AB_<NAME> is set ("1"/"on" -> "1", any other word as
    it is, lower case); FRONTIER_TOKEN_DIET=0 = off. "" = off."""
    if os.environ.get("FRONTIER_TOKEN_DIET", "1").strip() == "0":
        return ""
    v = (os.environ.get(f"FRONTIER_TOKEN_AB_{name}") or "").strip().lower()
    if v in ("", "0", "off", "no", "false"):
        return ""
    return "1" if v in ("1", "on", "yes", "true") else v


def _ab_target() -> str:
    """The model FRONTIER_TOKEN_AB_THREED_SONNET puts in an Opus model's place ("" = the lever is off)."""
    v = _token_ab("THREED_SONNET")
    return "" if not v else (v if v.startswith("claude-") else AB_SONNET)


def _ab_model(model: str, engine=None) -> str:
    """The model the 3D asks under FRONTIER_TOKEN_AB_THREED_SONNET (an Opus model -> Sonnet 5.5), else `model`."""
    new = _ab_target()
    if not new or "opus" not in str(model or "").lower():
        return model
    if (model, new) not in _AB_SAID:
        _AB_SAID.add((model, new))
        _say(engine, f"A/B FRONTIER_TOKEN_AB_THREED_SONNET — the director and its reviews run on {new} instead of {model}")
    return new


def _ab_env(env: dict, model: str) -> dict:
    """A `claude -p` environment with effort high said when the call runs on the Sonnet the A/B put in Opus' place."""
    if _ab_target() and model == _ab_target():
        return dict(env, CLAUDE_CODE_EFFORT_LEVEL="high")
    return env


def _cfg(engine, style: str) -> dict:
    look = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    c = dict(DEFAULTS)
    lt = look.get("threed") if isinstance(look.get("threed"), dict) else {}
    if "preset" in lt and not any(k in lt for k in ("share", "min_share", "max_share", "fill")):
        c.update(ACCENT)                          # an autostyle look on a footage channel: a few 3D shots, not 85 %
    c.update({k: v for k, v in lt.items() if k in DEFAULTS})
    c["model"] = _ab_model(c.get("model"), engine)          # token diet A/B (default off): Opus -> Sonnet 5.5
    p = str(c.get("preset") or "documentary").strip().lower()
    c["preset"] = p if p in (getattr(SB, "PRESETS", None) or ["documentary"]) else "documentary"
    # v3: real archival on the named people and events — only when real footage is switched on for the job; it caps
    # the 3D at 1 - archive_share and the 3D never fills those seconds (0 = today: nothing below changes)
    try:
        arch = max(0.0, min(0.6, float(c.get("archive_share") or 0.0)))
    except (TypeError, ValueError):
        arch = 0.0
    feats = getattr(engine, "_FEATURES", None) or {}
    if arch > 0 and feats and not feats.get("youtube"):
        arch = 0.0                                # no real footage on this job: nothing to keep room for
    c["archive_share"] = arch
    if arch > 0:
        c["fill"] = False
        c["max_share"] = min(float(c["max_share"]), 1.0 - arch)
    c["edge_fx"] = (arch > 0) if c.get("edge_fx") is None else bool(c.get("edge_fx"))
    c["photos"] = bool(c.get("photos"))
    try:
        c["films"] = max(0, min(8, int(c.get("films") or 0)))
    except (TypeError, ValueError):
        c["films"] = 0
    fill = c.get("fill")
    if isinstance(fill, str) and fill.lower() == "auto":
        # auto: a job with no footage switched on (YouTube, stock) is 3D everywhere the maps leave; AI images do not
        # count — make_video turns them on by itself when it finds no footage
        feats = getattr(engine, "_FEATURES", None) or {}
        fill = bool(feats) and not (feats.get("youtube") or feats.get("stock"))
    c["fill"] = bool(fill)
    if c["fill"]:                                 # a 3D-only video: the 3D takes every second the other scenes leave
        c["share"] = c["min_share"] = c["max_share"] = 1.0
    c["max_share"] = max(MAX_SHARE_FLOOR, min(1.0 if c["fill"] else 0.95, float(c["max_share"])))
    c["min_share"] = max(0.0, min(c["max_share"], float(c["min_share"])))
    c["share"] = max(c["min_share"], min(c["max_share"], float(c["share"])))
    c["review_rounds"] = max(0, min(6, int(c["review_rounds"])))
    c["moment_max_s"] = max(c["moment_min_s"] + 2.0, float(c["moment_max_s"]))
    c["moment_pref_s"] = max(c["moment_min_s"], min(c["moment_max_s"], float(c["moment_pref_s"])))
    return c


def _load_catalog(cfg: dict = None) -> dict:
    """the engine's catalog as this video's look sees it: a kind made for one look preset (its `look`: lib/game's game.*
    for QUEST) is listed, validated and repaired only under that look; a look with biomes of its own (game_*) films only
    in them. Documentary videos see exactly today's catalog."""
    cat = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
    look = SB.look_id((cfg or {}).get("preset")) if hasattr(SB, "look_id") else ""
    kinds = cat.get("kinds") or {}
    keep = {k: v for k, v in kinds.items() if not (isinstance(v, dict) and v.get("look") and v.get("look") != look)}
    if look and any(k.startswith("biome.") and isinstance(v, dict) and v.get("look") == look for k, v in keep.items()):
        keep = {k: v for k, v in keep.items() if not (k.startswith("biome.") and not (isinstance(v, dict) and v.get("look") == look))}
    # a look's own kind may extend a library kind under that look (game.npc extends cast: the chibi actions)
    for k, v in list(keep.items()):
        base = v.get("extends") if isinstance(v, dict) and v.get("look") == look else None
        if base and isinstance(keep.get(base), dict):
            keep[base] = dict(keep[base], actions=list(dict.fromkeys(list(keep[base].get("actions") or []) + list(v.get("actions") or []))))
    cat["kinds"] = keep
    return cat


def _say(engine, msg: str) -> None:
    (engine.log if engine is not None else print)(f"3D: {msg}")


def enabled(engine, style: str) -> bool:
    """3D runs only when the job's switches have it on AND the channel asks for it (look.threed)."""
    feats = getattr(engine, "_FEATURES", None) or {}
    look = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    return bool(feats.get("threed")) and bool(look.get("threed"))


# ── Claude ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _count(what: str, prompt: str, out: str, meta: dict = None) -> None:
    """what one call cost: the CLI's own token counts when it reports them, the characters always"""
    meta = meta or {}
    u = meta.get("usage") or {}
    with _LOCK:
        USAGE["in_chars"] += len(prompt or "")
        USAGE["out_chars"] += len(out or "")
        USAGE["in_tokens"] += int(u.get("input_tokens") or 0)
        USAGE["out_tokens"] += int(u.get("output_tokens") or 0)
        USAGE["cache_tokens"] += int(u.get("cache_read_input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0)
        USAGE["cost_usd"] = round(USAGE["cost_usd"] + float(meta.get("total_cost_usd") or 0.0), 4)
        USAGE["calls"].append({"what": what, "in_chars": len(prompt or ""), "out_chars": len(out or ""),
                               "in_tokens": int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0)
                               + int(u.get("cache_creation_input_tokens") or 0),
                               "out_tokens": int(u.get("output_tokens") or 0),
                               "cost_usd": float(meta.get("total_cost_usd") or 0.0), "s": meta.get("s")})


def _cc_ok(engine) -> bool:
    return (str(getattr(engine, "CLAUDE_PROVIDER", "")).lower() == "claudecode" and hasattr(engine, "_claude_exe")
            and not getattr(engine, "_HANDOFF_DIR", None))


def _cc(engine, prompt: str, model: str, images: list = None, what: str = "call") -> str:
    """one call through the Claude Code login (`claude -p`, JSON output so the tokens are counted); images are opened
    with its Read tool. Returns "" when the CLI could not answer (the caller falls back to Frontier's own call)."""
    paths = [str(Path(x).resolve()) for x in images or []][:10]
    full = prompt
    tools = ""
    if paths:
        tools = "Read"
        full = ("First read these image files so you can actually see them:\n" + "\n".join(f"- {x}" for x in paths)
                + "\n\n" + prompt)
    cmd = [engine._claude_exe(), "-p", "--model", model, "--tools", tools, "--strict-mcp-config", "--output-format",
           "json", "--no-session-persistence", "--disable-slash-commands", "--system-prompt", engine.CC_SYSTEM]
    if paths:
        cmd += ["--allowedTools", "Read", "--permission-mode", "dontAsk"]
        for d in sorted({str(Path(x).parent) for x in paths}):
            cmd += ["--add-dir", d]
    for attempt in range(2):
        t0 = time.time()
        try:
            r = subprocess.run(cmd, input=full, text=True, capture_output=True, env=_ab_env(engine._cc_env(), model),
                               timeout=int(getattr(engine, "CC_TIMEOUT", 900)) + 600, cwd=str(engine.CC_CWD),
                               encoding="utf-8", errors="replace")
        except (subprocess.TimeoutExpired, OSError) as e:
            _say(engine, f"{what}: Claude Code failed ({str(e)[:100]})")
            time.sleep(3)
            continue
        out, meta = (r.stdout or "").strip(), {}
        meter = getattr(engine, "meter_cli_reply", None)   # token diet: this call in the engine's per-kind meter too
        if callable(meter):
            try:
                meter(r.stdout or "", route="vision" if paths else "text", model=model, t0=t0, prompt=full,
                      returncode=r.returncode)
            except Exception:                                      # noqa: BLE001 - measuring never stops a render
                pass
        try:
            got = json.loads(out)
            if isinstance(got, list):                              # a stream of messages: the result is the last one
                got = next((x for x in reversed(got) if isinstance(x, dict) and x.get("type") == "result"), {})
            if isinstance(got, dict) and ("result" in got or got.get("type") == "result"):
                meta = got
                out = "" if got.get("is_error") else str(got.get("result") or "").strip()
        except ValueError:
            meta = {}                                              # plain text: an older CLI
        if r.returncode == 0 and out:
            meta["s"] = round(time.time() - t0, 1)
            _count(what, full, out, meta)
            return out
        low = ((r.stderr or "") + (r.stdout or "")).lower()
        _say(engine, f"{what}: Claude Code answered nothing ({((r.stderr or r.stdout or '').strip())[:100]})")
        if "authentication" in low or "oauth" in low or "usage limit" in low or "/login" in low:
            break
        time.sleep(3)
    return ""


def _ask(engine, model: str):
    def ask(prompt: str, max_tokens: int) -> str:
        with _LOCK:
            USAGE["director"] += 1
        full = prompt + engine._extra_block() if hasattr(engine, "_extra_block") else prompt
        with _claude_kind(engine, "threed"):
            if _cc_ok(engine):
                try:
                    out = _cc(engine, full, model, what="director")
                    if out:
                        return out
                except Exception as e:                             # noqa: BLE001 - Frontier's own call below
                    _say(engine, f"director: Claude Code unavailable ({str(e)[:100]})")
            out = engine.claude(full, model, max_tokens=max_tokens)
        _count("director", full, out)
        return out
    return ask


def _look(engine, prompt: str, images: list, model: str, max_tokens: int) -> str:
    """Claude looking at the contact sheets: through the Claude Code login the sheets are opened with the Read tool and
    the chosen model answers (Frontier's own vision call always uses its default model); otherwise claude_vision()."""
    with _LOCK:
        USAGE["review"] += 1
    with _claude_kind(engine, "threed.review"):
        if _cc_ok(engine):
            try:
                out = _cc(engine, prompt, model, images, what="review")
                if out:
                    return out
            except Exception as e:                                 # noqa: BLE001 - the API route below still works
                _say(engine, f"review: Claude Code unavailable ({str(e)[:100]})")
        out = engine.claude_vision(prompt, list(images), model=model, max_tokens=max_tokens)
    _count("review", prompt, out)
    return out


# ── the narration: sentences on the voice's own clock ──────────────────────────────────────────────────────────────────
def sentences(engine, job: Path, srt: Path) -> list:
    """[(t0, t1, text)] — every sentence of the narration, timed word by word (whisper's word clock when it heard the
    cue, else each word by its letters inside its subtitle cue)."""
    out, cur = [], []
    for w, a, b in word_clock(engine, job, srt):
        cur.append((w, a, b))
        if re.search(r"[.!?…][\"'”’)\]]*$", w):
            out.append((cur[0][1], cur[-1][2], " ".join(x[0] for x in cur)))
            cur = []
    if cur:
        out.append((cur[0][1], cur[-1][2], " ".join(x[0] for x in cur)))
    return out


def word_clock(engine, job: Path, srt: Path) -> list:
    """[(word, t0, t1)] — every word of the narration on the voice's clock (the director cuts on words)"""
    cues = engine._parse_srt_full(srt.read_text(encoding="utf-8"))
    clock = {}
    try:
        clock = engine._word_clock(job, srt) or {}
    except Exception:                                             # noqa: BLE001 - letters instead
        clock = {}
    words = []
    for k, (st, en, txt) in enumerate(cues):
        ws = (txt or "").split()
        if not ws:
            continue
        heard = clock.get(k)
        if heard and len(heard) == len(ws):
            words += [(w, float(a), float(b)) for w, (a, b) in zip(ws, heard)]
            continue
        wt = [len(re.sub(r"\W", "", w)) + 1 for w in ws]
        tot, acc = float(sum(wt) or 1), 0
        for w, x in zip(ws, wt):
            a = st + (en - st) * acc / tot
            acc += x
            words.append((w, a, st + (en - st) * acc / tot))
    return words


def _cuts(sents: list) -> list:
    """the natural cut points: the middle of the pause after every sentence"""
    return [round((sents[i][1] + sents[i + 1][0]) / 2.0, 3) for i in range(len(sents) - 1)]


def _words_in(sents: list, a: float, b: float) -> str:
    return " ".join(t for s0, s1, t in sents if s1 > a + 0.15 and s0 < b - 0.15)


def load_beats(engine, job: Path, moments: list, sents: list) -> str:
    """the script writer's must-show list (<job>/beats.md, optional): each beat's sentence is matched to the caption
    sentences (tolerantly: the words overlap, the first words weigh more) and its things go to the moment that holds
    it as `beats` — the director keeps them as musts (the must-show floor), the checks hold them to their words.
    D2 (30 Sep): the file's header (recurring devices, outfits, markers, readouts, don'ts) and each section's prose are
    NOTES, not beats: the header goes to every director call (returned here and kept in threed/notes.txt), a section's
    prose to the moments of its beats. -> the global notes text ("" when none)"""
    f = job / "beats.md"
    if not f.exists():
        return ""
    try:
        doc = SB.parse_beats_doc(f.read_text(encoding="utf-8"))
        beats = doc["beats"]
        n = SB.attach_beats(moments, sents, beats, log=lambda x: engine.log("  " + x), sections=doc.get("sections"))
        notes = SB.notes_text(doc)
    except Exception as e:                                        # noqa: BLE001 - beats are a bonus, never a failure
        _say(engine, f"beats.md skipped — {type(e).__name__}: {str(e)[:160]}")
        return ""
    items = sum(len(m.get("beats") or []) for m in moments)
    _say(engine, f"beats.md — {n} of {len(beats)} script beats matched to the captions, {items} things to show"
                 + (f"; {len(doc.get('notes') or [])} lines of notes for the whole film" if notes else "")
                 + (" (structured)" if doc.get("mode") == "structured" else ""))
    try:
        (job / "threed").mkdir(parents=True, exist_ok=True)
        (job / "threed" / "notes.txt").write_text(notes, encoding="utf-8")
    except OSError:
        pass
    return notes


def _notes_of(job: Path) -> str:
    try:
        return (job / "threed" / "notes.txt").read_text(encoding="utf-8")
    except OSError:
        return ""


# ── moments: where the 3D goes ────────────────────────────────────────────────────────────────────────────────────────
def plan_moments(segs: list, sents: list, total: float, cfg: dict, log=print, words: list = None) -> tuple:
    """-> (moments [{id, t0, t1, text, words}], graphics to drop [paths]). The 3D takes the free stretches between the
    other scenes, trimmed at sentence ends to the channel's share (footage keeps the rest); when the other scenes
    leave less than min_share, plain graphics inside long 3D stretches give way. v2: a moment may be long (up to
    moment_max_s) — the director cuts it into 2-5 s shots anyway; `words` = [[word, start s]] for cutting on words."""
    cuts = _cuts(sents)
    occ = sorted((float(a), float(a) + float(d), str(p)) for a, p, d in segs)
    min_run = SB.engine_min_shot() if cfg.get("fill") else MIN_RUN_S

    def free_runs(occupied):
        runs, t = [], 0.0
        for a, b, _ in sorted(occupied):
            if a - t >= min_run:
                runs.append([t, a])
            t = max(t, b)
        if total - t >= min_run:
            runs.append([t, total])
        return runs

    dropped = []
    runs = free_runs(occ)
    share = sum(b - a for a, b in runs) / max(1.0, total)
    # too little room: plain graphics (not a map, page, photo...) give way, the shortest first
    while share < cfg["min_share"]:
        plain = [o for o in occ if not Path(o[2]).name.startswith(PROTECTED)]
        if not plain:
            break
        victim = min(plain, key=lambda o: o[1] - o[0])
        occ.remove(victim)
        dropped.append(victim[2])
        runs = free_runs(occ)
        share = sum(b - a for a, b in runs) / max(1.0, total)
    # too much: the last sentence of the longest stretch goes to footage, until the share fits
    guard = 0
    while share > cfg["max_share"] and guard < 200:
        guard += 1
        runs.sort(key=lambda r: r[1] - r[0], reverse=True)
        r = runs[0]
        inner = [c for c in cuts if r[0] + MIN_RUN_S <= c <= r[1] - 1.5]
        target = max(r[0] + MIN_RUN_S, r[1] - (share - cfg["share"]) * total)
        if not inner:
            runs.pop(0)                                 # one sentence long: it goes to footage whole
        else:
            r[1] = min(inner, key=lambda c: abs(c - target)) if r[1] - target > 1.0 else inner[-1]
        runs = [x for x in runs if x[1] - x[0] >= MIN_RUN_S]
        share = sum(b - a for a, b in runs) / max(1.0, total)
    runs.sort()
    # moments: a run cut at the sentence ends into moment_min_s..moment_max_s pieces (v2: 4-24 s, ~14 s preferred)
    moments = []
    for a, b in runs:
        inner = [c for c in cuts if a + 0.5 < c < b - 0.5]
        t = a
        while t < b - 0.01:
            ends = [c for c in inner if c > t + cfg["moment_min_s"] - 0.01 and c <= t + cfg["moment_max_s"]]
            if b - t <= cfg["moment_max_s"] + 2.0 or not ends:
                nxt = b if (b - t <= cfg["moment_max_s"] + 2.0 or not [c for c in inner if c > t + 0.5]) else \
                    min([c for c in inner if c > t + cfg["moment_min_s"] - 0.01] or [b])
            else:
                # prefer a cut near moment_pref_s: a few sentences, one beat of the story
                nxt = min(ends, key=lambda c: abs((c - t) - cfg["moment_pref_s"]))
            if b - nxt < cfg["moment_min_s"]:
                nxt = b                                  # never leave a sliver: the last moment takes it
            moments.append({"id": len(moments), "t0": round(t, 3), "t1": round(nxt, 3),
                            "text": _words_in(sents, t, nxt)})
            t = nxt
    moments = [m for m in moments if m["t1"] - m["t0"] >= (min_run if cfg.get("fill") else 2.0)
               and (m["text"].strip() or cfg.get("fill"))]
    for i, m in enumerate(moments):
        m["id"] = i
        if words:
            m["words"] = [[w, round(max(m["t0"], wa), 2)] for w, wa, wb in words
                          if wb > m["t0"] + 0.05 and wa < m["t1"] - 0.05]
    got = sum(m["t1"] - m["t0"] for m in moments)
    log(f"3D: moments — {len(moments)} moments, {got:.1f} s of {total:.1f} s ({100 * got / max(1.0, total):.0f} %)"
        + (f"; {len(dropped)} graphic(s) give way" if dropped else ""))
    return moments, dropped


def _add_tails(moments: list, full: list, arch: list, sents: list, words: list, log=print, starts: list = None,
               total: float = 0.0) -> list:
    """FILM 1: the seconds archive_reserve cut off a kept sentence (its tail) join the 3D — merged into the moment it
    touches, else a moment of its own (never under MIN_RUN_S); ids renumbered in time order"""
    out = [dict(m) for m in moments]
    cut = {name: (float(a), float(a) + float(d)) for a, name, d in arch}
    for a, name, d in full:
        if name not in cut:
            continue
        t0, t1 = cut[name][1], float(a) + float(d)
        nb = [x for x in (starts or []) + ([total] if total else []) if t1 - 0.01 <= x <= t1 + 1.0]
        if nb:
            t1 = min(nb)                          # a sliver up to the next scene would be the same clip again
        if t1 - t0 < 0.3:
            continue
        nxt = next((m for m in out if abs(m["t0"] - t1) < 0.06), None)
        if nxt is not None:
            nxt["t0"] = round(t0, 3)
        elif t1 - t0 >= MIN_RUN_S:
            out.append({"id": -1, "t0": round(t0, 3), "t1": round(t1, 3)})
        else:
            continue
        log(f"3D: {t1 - t0:.1f} s after the archival burst at {float(a):.1f} s are 3D now")
    for m in sorted(out, key=lambda m: m["t0"]):
        m["text"] = _words_in(sents, m["t0"], m["t1"])
        if words:
            m["words"] = [[w, round(max(m["t0"], wa), 2)] for w, wa, wb in words if wb > m["t0"] + 0.05 and wa < m["t1"] - 0.05]
    out.sort(key=lambda m: m["t0"])
    for i, m in enumerate(out):
        m["id"] = i
    return out


def sections(moments: list, cfg: dict) -> list:
    """moments grouped into sections of about `section_s` of 3D — one director call each"""
    out, cur, acc = [], [], 0.0
    for m in moments:
        d = m["t1"] - m["t0"]
        if cur and acc + d > cfg["section_s"]:
            out.append(cur)
            cur, acc = [], 0.0
        cur.append(m)
        acc += d
    if cur:
        out.append(cur)
    # a short tail is not worth its own call (the prompt is ~17k tokens): it joins the section before it when the
    # two stay within 1.3 x section_s
    if len(out) >= 2:
        tail = sum(m["t1"] - m["t0"] for m in out[-1])
        prev = sum(m["t1"] - m["t0"] for m in out[-2])
        if tail < 0.4 * cfg["section_s"] and tail + prev <= 1.3 * cfg["section_s"]:
            last = out.pop()                      # pop first: `out[-2] = out[-2] + out.pop()` indexes after the pop
            out[-1] = out[-1] + last
    return out


# ── v3: real archival on the named people and events (fern: "an archival burst proves it is real") ─────────────────
# plan_moments leaves footage where its arithmetic ends (the tail of the longest 3D run). With look.threed.archive_share
# > 0 the sentences the job's real clips were found FOR (clips.json "line", make_video._footage_lines) — the ones that
# name a person, a place, an institution or a year first, archive.org / archive-kind shots first — are kept for real
# footage BEFORE the 3D is planned: pseudo-scenes "arch_*" that plan_moments treats as occupied (PROTECTED) and that
# never reach the timeline; footage fills them as always, each clip on its own sentence. The cold open stays 3D
# (archive_after_s), one archival burst is at most archive_burst_s. archive_share 0 (the default) = nothing kept.
ARCH_PREFIX = "arch_"
ARCH_KINDS = ("archive", "still", "news")         # youtube catalog shot kinds that read as documents of the time
_YEAR_RE = re.compile(r"\b(1[5-9]\d\d|20[0-4]\d)s?\b|\b(eighteen|nineteen|twenty)[- ](hundred|oh|ten|eleven|twelve|"
                      r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|"
                      r"sixty|seventy|eighty|ninety)\b", re.I)
_NOT_NAMES = {"i", "i'm", "i've", "i'd", "i'll", "ok", "tv"}


def _named(text: str) -> int:
    """how many names a sentence says: capitalised words after its first word (people, places, institutions, the SS)
    + 1 for a year"""
    ws = [w.strip("\"'“”‘’„«»()[],.;:!?…-") for w in str(text or "").split()]
    return (sum(1 for w in ws[1:] if w[:1].isupper() and w.lower() not in _NOT_NAMES)
            + (1 if _YEAR_RE.search(str(text or "")) else 0))


def _clip_kind(job: Path, row: dict, cache: dict) -> tuple:
    """(kind, quality) of the catalog shot a real clip was cut from (youtube/catalog/<video>.json), ("", 0) unknown"""
    vid = str(row.get("video") or "")
    if vid not in cache:
        cache[vid] = {}
        for nm in dict.fromkeys((re.sub(r"[^A-Za-z0-9_.-]+", "_", vid)[:110], vid)):
            try:
                cache[vid] = json.loads((job / "youtube" / "catalog" / f"{nm}.json").read_text(encoding="utf-8"))
                break
            except (OSError, ValueError):
                continue
    best, got = 9e9, ("", 0)
    for sh in (cache[vid] or {}).get("shots") or []:
        m = re.match(r"(\d+):(\d+(?:\.\d+)?)", str(sh.get("start") or ""))
        if not m:
            continue
        d = abs(int(m.group(1)) * 60 + float(m.group(2)) - float(row.get("start") or 0))
        if d < best:
            try:
                q = int(float(sh.get("quality") or 0))
            except (TypeError, ValueError):
                q = 0
            best, got = d, (str(sh.get("kind") or ""), q)
    return got if best <= 3.0 else ("", 0)


ARCH_HOLD_S = 3.0                 # FILM 1 (5 Oct 2026): the seconds ONE real clip may hold a kept sentence (+0.5 per span)


def archive_reserve(engine, job: Path, sents: list, cfg: dict, segs: list = None, total: float = 0.0,
                    log=None, words: list = None, info: dict = None) -> list:
    """-> [(t0, "arch_<clip>", dur)]: the sentences kept for real archival before the 3D is planned (about
    look.threed.archive_share of the video; each span runs from the pause before its sentence to the pause after it, so
    the 3D moments still cut at sentence ends). [] when archive_share is 0 or no real clip was found for a sentence."""
    share = float(cfg.get("archive_share") or 0.0)
    if share <= 0 or not sents:
        return []
    say = log or (lambda msg: _say(engine, msg))
    total = float(total or sents[-1][1])
    try:
        rows = json.loads((job / "youtube" / "clips.json").read_text(encoding="utf-8"))
        rows = [r for r in rows if isinstance(r, dict)]
    except (OSError, ValueError, TypeError):
        rows = []
    try:
        line_at = (engine._footage_lines(job) or {}) if rows else {}
        secs = engine._footage_seconds(job) or {}
    except Exception as e:                                        # noqa: BLE001 - archive is a bonus: the 3D as before
        say(f"archive — the clips' sentences are unknown ({type(e).__name__}: {str(e)[:100]}); nothing kept")
        return []
    if not line_at:
        say("archive — no real clip was found for a sentence: the 3D is planned as before")
        return []
    cuts = _cuts(sents)
    cat, groups = {}, {}                          # sentence index -> [(score, clip name, seconds, archive.org?)]
    for r in rows:
        name = Path(str(r.get("path") or "")).name
        if name not in line_at:
            continue
        t = float(line_at[name])
        inside = [k for k, (a, b, _) in enumerate(sents) if a - 0.6 <= t <= b]
        i = min(inside or range(len(sents)), key=lambda k: abs(sents[k][0] - t))   # nearest start, not the earliest
        if not inside and abs(sents[i][0] - t) > 3.0:
            continue
        kind, q = _clip_kind(job, r, cat)
        ia = str(r.get("video") or "").startswith("ia:")
        sc = (2.0 if ia else 0.0) + (1.0 if kind in ARCH_KINDS else 0.0) + 0.2 * max(0, min(5, q))
        try:
            sec = float(secs.get(name) or r.get("dur") or 0.0)
        except (TypeError, ValueError):
            sec = 0.0
        groups.setdefault(i, []).append((round(sc, 3), name, sec, ia))
    occ = sorted((float(a), float(a) + float(d)) for a, _, d in (segs or []))

    def overlap(a, b):
        return sum(max(0.0, min(b, y) - max(a, x)) for x, y in occ)

    after = float(cfg.get("archive_after_s") or 0.0)
    ranked = []
    for i, cl in groups.items():
        a = cuts[i - 1] if i > 0 else 0.0
        b = cuts[i] if i < len(cuts) else total
        if b - a < 1.0 or a < after or overlap(a, b) > 0.5 * (b - a):
            continue                              # the cold open, or another scene (a map, a page) has these words
        cl.sort(key=lambda x: (-x[0], x[1]))
        best = cl[:3]
        score = ((2.0 if _named(sents[i][2]) else 0.0) + sum(x[0] for x in best) / len(best)
                 + min(1.0, sum(x[2] for x in cl) / (b - a)))
        ranked.append((round(score, 3), i, a, b, cl))
    ranked.sort(key=lambda x: (-x[0], x[2]))
    target, got, keep = share * total, 0.0, []
    burst = float(cfg.get("archive_burst_s") or 14.0)
    for score, i, a, b, cl in ranked:
        if got >= target - 0.5:
            break
        lo, hi, grew = a, b, True                 # the burst this sentence joins: kept spans closer than a 3D moment
        while grew:
            grew = False
            for x, y, *_ in keep:
                if x < hi + MIN_RUN_S and y > lo - MIN_RUN_S and (x < lo or y > hi):
                    lo, hi, grew = min(lo, x), max(hi, y), True
        if hi - lo > burst + 0.01:
            continue
        keep.append((a, b, i, score, cl))
        got += (b - a) - overlap(a, b)
    keep.sort()
    # FILM 1 (5 Oct 2026): one clip never holds a long sentence — the sample's bursts are 0.8-1.3 s a clip; the
    # Doolittle run held one grey-sea clip 8.3 s on "A Japanese picket boat spotted the Hornet, so the launch came about
    # two hundred miles farther out than planned". A span longer than its clips can carry (ARCH_HOLD_S each + 0.5)
    # by at least a 3D run keeps its head (the named thing comes first), cut at a word end; the 3D takes the tail
    trimmed, cut_keep, full = 0.0, [], []
    for a, b, i, sc, cl in keep:
        full.append((round(a, 3), f"{ARCH_PREFIX}{Path(cl[0][1]).stem}", round(b - a, 3)))
        cap = ARCH_HOLD_S * max(1, len({x[1] for x in cl})) + 0.5
        if b - a > cap + MIN_RUN_S + 0.25:
            e = a + cap
            ends = [float(w[2]) for w in (words or []) if a + cap - 0.8 <= float(w[2]) <= a + cap + 0.6]
            if ends:
                e = min(ends, key=lambda x: abs(x - (a + cap)))
            if overlap(a, e) > 0.5 * (e - a):     # the head is mostly another scene (a map, a page): keep it whole
                cut_keep.append((a, b, i, sc, cl))
                continue
            trimmed += b - e
            say(f"archive — '{sents[i][2][:60]}' keeps {e - a:.1f} s of {b - a:.1f} s for its "
                f"{len({x[1] for x in cl})} clip(s); the 3D takes the other {b - e:.1f} s")
            b = e
        cut_keep.append((a, b, i, sc, cl))
    keep = cut_keep
    got -= trimmed
    if info is not None:
        info["trimmed_s"] = round(trimmed, 2)
        info["full"] = full
    out = [(round(a, 3), f"{ARCH_PREFIX}{Path(cl[0][1]).stem}", round(b - a, 3)) for a, b, i, sc, cl in keep]
    n_ia = sum(1 for *_, cl in keep for x in cl if x[3])
    try:
        (job / "threed").mkdir(parents=True, exist_ok=True)
        (job / "threed" / "archive.json").write_text(json.dumps(
            {"share": share, "kept_s": round(got, 2), "total_s": round(total, 2), "trimmed_s": round(trimmed, 2),
             "spans": [{"t0": round(a, 2), "t1": round(b, 2), "score": sc, "sentence": sents[i][2][:240],
                        "clips": [x[1] for x in cl]} for a, b, i, sc, cl in keep]}, indent=1, ensure_ascii=False),
            encoding="utf-8")
    except OSError:
        pass
    say(f"archive — {len(out)} sentence(s), {got:.0f} s = {100 * got / max(1.0, total):.0f} % of the video kept for real "
        f"archival (target {100 * share:.0f} %, {n_ia} archive.org clip(s) on them)")
    return out


def _context(segs: list, moments: list, total: float, sents: list, arch: list = None) -> str:
    """what owns the seconds between the 3D moments: 2D graphics, maps, pages — or real footage (v3: the spans
    archive_reserve kept for the named people and events are named as real archival film, so the director bookends
    them; none = today's text)"""
    rows, t = [], 0.0
    spans = sorted([(m["t0"], m["t1"], "3D") for m in moments] +
                   [(float(a), float(a) + float(d), Path(str(p)).stem) for a, p, d in segs])
    kept = [(float(a), float(a) + float(d)) for a, _p, d in arch or []]

    def footage(a, b):
        hit = any(x < b - 0.3 and y > a + 0.3 for x, y in kept)
        return "REAL ARCHIVAL FILM (a burst on the named people / events)" if hit else "real footage"
    for a, b, what in spans:
        if a - t > 1.0:
            rows.append(f"{t:6.1f}-{a:6.1f} {footage(t, a)}: {_words_in(sents, t, a)[:160]}")
        if what != "3D":
            kind = ("map" if what.startswith("map_") else "newspaper page" if what.startswith("headline_") else
                    "real photo" if what.startswith(("spot_", "objects_")) else "2D graphic")
            rows.append(f"{a:6.1f}-{b:6.1f} {kind} ({what}): {_words_in(sents, a, b)[:160]}")
        t = max(t, b)
    if total - t > 1.0:
        rows.append(f"{t:6.1f}-{total:6.1f} {footage(t, total)}: {_words_in(sents, t, total)[:160]}")
    return "\n".join(rows) or "(none: the 3D carries the whole video)"


# ── rendering (threed/render.py in its own process, one GPU job at a time) ─────────────────────────────────────────────
_CLOUD3D = {"style": None}                    # cloud3d (opt-in, threed_cloud.py): the style whose look.v6.cloud3d is on


def _render(engine, video: dict, outdir: Path, args: list, what: str, total_scenes: int = 0, progress=None) -> dict:
    outdir = Path(outdir).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    vf = outdir / "video.json"
    vf.write_text(json.dumps(video, indent=1, ensure_ascii=False), encoding="utf-8")
    extra = _assets_args(video, outdir)           # v3: real photos (photo_pool) — [] for every video without one
    if extra is None:
        _say(engine, f"{what} — a shot shows a real photo but this engine cannot load photos yet (render.py --assets, "
                     f"the v3 update): it renders a blank card there")
        extra = []
    if os.environ.get("THREED_CLOUD") or _CLOUD3D["style"]:      # cloud3d (opt-in): mp4 renders on RunPod GPUs; None = here
        try:
            if str(HERE) not in sys.path:
                sys.path.insert(0, str(HERE))
            import threed_cloud
            crep = threed_cloud.render_video(engine, video, outdir, args, extra, what, progress, style=_CLOUD3D["style"])
            if crep is not None:
                return crep
        except Exception as e:                                     # noqa: BLE001 - this computer renders instead
            _say(engine, f"{what} — cloud 3D skipped ({type(e).__name__}: {str(e)[:160]})")
    cmd = [sys.executable, str(RENDER), str(vf), str(outdir)] + args + extra
    env = dict(os.environ)
    logf = outdir / "render_stdout.log"
    t0 = time.time()
    done = 0
    with open(logf, "w", encoding="utf-8") as lf:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
                             encoding="utf-8", errors="replace", cwd=str(ROOT))
        waiting = False
        for line in p.stdout:
            lf.write(line)
            lf.flush()
            if "[gpulock]" in line and not waiting:
                waiting = True
                _say(engine, f"{what} — waiting for another render to finish (one GPU job at a time)")
            if progress and re.search(r"^\s+\S+: -> \S+\.mp4", line):
                done += 1
                progress(done)
        rc = p.wait()
    rep = {}
    try:
        rep = json.loads((outdir / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if not rep.get("scenes"):
        tail = logf.read_text(encoding="utf-8", errors="replace")[-600:] if logf.exists() else ""
        raise RuntimeError(f"{what}: the renderer stopped (exit {rc}) — {tail.strip()[-300:]}")
    rep["_s"] = round(time.time() - t0, 1)
    return rep


_RENDER_FLAGS = {}


def _renderer_takes(flag: str) -> bool:
    """the installed threed/render.py accepts this command-line flag (v3's --assets comes with the engine update)"""
    try:
        key = (flag, RENDER.stat().st_mtime)
        if key not in _RENDER_FLAGS:
            _RENDER_FLAGS[key] = f'"{flag}"' in RENDER.read_text(encoding="utf-8")
        return _RENDER_FLAGS[key]
    except OSError:
        return False


def _assets_args(video: dict, outdir: Path):
    """v3: ["--assets", <job>/threed/assets] when a scene shows a real photo ("src": "assets/<sha>.jpg", photo_pool);
    [] when none does (today's command line, byte for byte); None when one does but the folder or the renderer's flag
    is missing (the caller says so; the engine draws a blank card)"""
    if '"assets/' not in json.dumps(video, ensure_ascii=False):
        return []
    outdir = Path(outdir).resolve()
    root = next((p for p in [outdir, *outdir.parents] if p.name == "threed"), None)
    adir = root / "assets" if root is not None else None
    if adir is None or not adir.is_dir() or not _renderer_takes("--assets"):
        return None
    return ["--assets", str(adir)]


CODE_RE = re.compile(r"^\s*([a-z][a-z0-9_]{2,24}):\s")        # the engine's stable QA codes ("interior_water: ...")


def _issue_str(i) -> str:
    if isinstance(i, dict):
        what = i.get("code") or i.get("what") or i.get("rule") or ""
        rng = f" @ {float(i.get('from', 0)):.1f}-{float(i.get('to', 0)):.1f}s" if "from" in i else \
            (f" @ {float(i['t']):.1f}s" if isinstance(i.get("t"), (int, float)) else "")
        det = i.get("msg") or i.get("detail") or i.get("who") or ""
        return f"{what}{rng}{(': ' + str(det)) if det else ''}"[:200]
    return str(i)[:200]


NO_SUBJECT_AREA = 0.01     # measured no_subject: the camera target covers < 1 % of the frame (grabFrame's 192x108 mask)
NO_SUBJECT_SHARE = 0.6     # ...in >= 60 % of the measured stills
MASK_PX = 192 * 108
UNMEASURED = ("feature.", "biome.", "world.",       # carved into the ground: no mesh of its own to measure
              "space.earth", "space.magma_earth", "space.moon", "space.mars", "space.venus", "space.mercury",
              "space.jupiter", "space.saturn", "space.uranus", "space.neptune", "space.pluto", "space.titan",
              "space.charon", "space.sun", "space.lineup", "space.solar_system", "space.starfield")
# (the planets measure 0 % in the mask while on screen — E4's space_subject_small judges them by their angular size)


def _no_subject(sc: dict) -> str:
    """D2 (30 Sep): the frames of a shot whose hero is not there — Robin's empty grass (the moldavite drops at 0.4 %),
    the pale empty sky (scale.asteroid at 0 %), the tiny chum in a forest fly-over. From the preview stills' target
    stats (qa.js silhouetteSep's mask: the camera target's pixels). Figures are the cameraQA's (subject_small)."""
    tg = [st.get("target") for st in sc.get("stills") or [] if isinstance(st.get("target"), dict)]
    if not tg:
        return ""
    who = str(tg[0].get("who") or "")
    if who.split(" ")[-1].startswith(UNMEASURED):
        return ""
    vals = []
    for t in tg:
        a = float(t.get("area") or 0) / MASK_PX
        if a > 0.85 and t.get("sep") is None:
            continue                                   # an fx shell over the whole frame: not measurable
        vals.append(a)
    if len(vals) < 2:
        return ""
    small = [a for a in vals if a < NO_SUBJECT_AREA]
    if len(small) / len(vals) < NO_SUBJECT_SHARE:
        return ""
    if who.split(" ")[-1].startswith("fx."):
        # an effect draws sprites and glows the mask does not see (a rain of glowing drops measured 0.03 %): it is empty
        # only when the frame itself is mostly flat too (the pixels corroborate)
        flat = []
        for st in sc.get("stills") or []:
            f = st.get("file")
            if f and Path(f).exists():
                h = _pixel_hints(Path(f))
                flat.append(bool(h) and (h.get("flat", 0) > 0.55 or h.get("std", 99) < 12))
        if not flat or sum(flat) / len(flat) < NO_SUBJECT_SHARE:
            return ""
    return (f"no_subject: the camera target {who} covers under {NO_SUBJECT_AREA * 100:.0f} % of the frame in {len(small)} "
            f"of {len(vals)} stills (at most {max(vals) * 100:.1f} %): an empty frame of ground or sky — bring the camera to "
            f"the hero (its size x 3-6 away), or make the shot about something that fills the frame")


def _issues(rep: dict) -> dict:
    """the engine's own checks, per scene, in words the reviewer can act on: camera QA, re-plans, load warnings, frame
    checks, locomotion, per-still warnings — and every coded issue string the engine reports anywhere in the scene's
    record (E1's `interior_water:`, `clipping:`, `face_blown:`, `blown_area:`, `label_hidden:`, `label_clipped:`,
    `static_camera:`, `heading_snap:`, `subject_small:` ... are passed through as they come)"""
    out = {}
    for s in rep.get("scenes") or []:
        v = []
        qa = s.get("qa") or {}
        load = s.get("load") or {}
        if s.get("status") == "error":
            v.append("FAILED TO BUILD: " + str(s.get("error", ""))[:220])
        # qa.issues: the camera/locomotion ranges are dicts {what, from, to}; E1's quality codes are strings
        # "<code>: text" (they never flip qa.ok) — the two are reported apart
        cam_iss = [i for i in (qa.get("issues") or []) if not isinstance(i, str)]
        codes = [i for i in (qa.get("issues") or []) if isinstance(i, str)]
        if qa and not qa.get("ok", True):
            v.append("camera QA FAILED (the scene would not be rendered): " + "; ".join(
                _issue_str(i) for i in cam_iss[:4]))
        elif cam_iss:
            v += ["camera: " + _issue_str(i) for i in cam_iss[:3]]
        v += ["engine QA: " + i[:200] for i in codes[:8]]
        cam = load.get("camera") or {}
        if cam.get("requested") and cam.get("move") and cam["requested"] != cam["move"]:
            v.append(f"the camera move was replaced: asked {cam['requested']}, got {cam['move']} (path unsafe)")
        changes = [str(c) for c in (cam.get("changes") or [])]
        dart = any("FPV dart" in c for c in changes)                  # E2 v2: an unflyable FPV is flown as a dart
        ch = [c for c in changes if any(k in c for k in ("lifted", "re-plan", "side-step", "fell back", "strict",
                                                         "break the safety", "still failing"))
              and not (dart and ("still failing" in c or "re-plan" in c))]
        if dart:
            v.append("camera: the FPV was flown as a straight FPV dart past the subject (a valid FPV shot; for the full "
                     "weave give it >= 3.6 s and more altitude)")
        if ch:
            v.append("camera safety: " + "; ".join(c[:160] for c in ch[:3]))
        for i in (cam.get("issues") or [])[:3]:
            v.append("camera: " + _issue_str(i))
        for w in (load.get("warnings") or [])[:6]:
            v.append("engine warning: " + str(w)[:160])
        fc = s.get("frame_checks") or {}
        bad = {k: fc.get(k) for k in ("black", "blown", "jumps") if fc.get(k)}
        if bad:
            v.append("frame checks: " + ", ".join(f"{k} frames {str(x[:6])}" for k, x in bad.items()))
        lo = qa.get("locomotion") or {}
        if lo and not lo.get("ok", True):
            v.append("locomotion FLAGGED: " + "; ".join(f"{f.get('who')} {f.get('what')}" for f in (lo.get("flagged") or [])[:3]))
        for st in s.get("stills") or []:
            for w in ((st.get("qa") or {}).get("warnings") or [])[:3]:
                v.append(f"at {float(st.get('t', 0)):.1f}s: {_issue_str(w)}")
        # anything else the engine flagged with a code, wherever it put it
        seen = set(v)
        stack = [(k, x) for k, x in s.items() if k not in ("stills", "load", "id", "error", "mp4")]
        stack += [(k, x) for k, x in load.items() if k not in ("warnings", "camera")]
        while stack:
            k, x = stack.pop()
            if isinstance(x, dict):
                stack += list(x.items())
            elif isinstance(x, list):
                stack += [(k, y) for y in x[:40]]
            elif isinstance(x, str) and CODE_RE.match(x):
                line = f"engine QA: {x[:200]}"
                if line not in seen and not any(x[:60] in y for y in seen):
                    seen.add(line)
                    v.append(line)
        ns = _no_subject(s)
        if ns:
            v.insert(0, "engine QA: " + ns)
        out[str(s.get("id"))] = v[:12]
    return out


def contact_sheets(rep: dict, scenes: list, out_stem: Path, info: dict = None, per_sheet: int = 6,
                   frames: int = 5, width: int = 1920) -> tuple:
    """v2: every scene is one ROW of its `frames` preview stills (a motion strip: start -> end of the shot), at most
    `per_sheet` rows per image (~1920 px wide), the scene id, its times, move and scale over the row and each frame's
    time on the tile. -> ([sheet paths], legend lines for the prompt)"""
    from PIL import Image, ImageDraw, ImageFont
    info = info or {}
    stills = {str(s.get("id")): s.get("stills") or [] for s in rep.get("scenes") or []}
    gap, head = 6, 30
    tile_w = (width - (frames + 1) * gap) // frames
    th = int(tile_w * 9 / 16)
    try:
        font = ImageFont.truetype(str(ROOT / "engine" / "fonts" / "Inter-SemiBold.ttf"), 19)
        small = ImageFont.truetype(str(ROOT / "engine" / "fonts" / "Inter-SemiBold.ttf"), 15)
    except OSError:
        font = small = ImageFont.load_default()
    paths, legend = [], []
    chunks = [scenes[i:i + per_sheet] for i in range(0, len(scenes), per_sheet)]
    for k, chunk in enumerate(chunks):
        sheet = Image.new("RGB", (width, len(chunk) * (th + head + gap) + gap), (16, 16, 16))
        d = ImageDraw.Draw(sheet)
        for r, sc in enumerate(chunk):
            y = gap + r * (th + head + gap)
            meta = info.get(sc["id"]) or {}
            t0 = meta.get("t0")
            when = f"{t0:.1f}-{t0 + float(sc['dur']):.1f} s" if isinstance(t0, (int, float)) else f"{float(sc['dur']):.1f} s"
            title = f"{r + 1}. {sc['id']}   {when} ({float(sc['dur']):.1f} s)   {meta.get('kind', sc.get('camera', {}).get('move', ''))}" \
                    f"   {meta.get('scale', '')}" + (f"   SHOWS: {meta['shows']}" if meta.get("shows") else "")
            words = str(meta.get("words") or "")
            d.rectangle([0, y, width, y + head - 4], fill=(34, 30, 24))
            d.text((gap + 2, y + 4), title, fill=(240, 226, 190), font=font)
            if words:
                tw = d.textlength(title, font=font) if hasattr(d, "textlength") else len(title) * 10
                room = max(0, int((width - tw - 60) / 8.2))
                if room > 12:
                    d.text((gap + tw + 30, y + 7), ("“" + words[:room - 2] + ("…" if len(words) > room - 2 else "") + "”"),
                           fill=(160, 160, 150), font=small)
            got = stills.get(sc["id"]) or []
            ts = []
            for c in range(frames):
                x = gap + c * (tile_w + gap)
                st = got[c] if c < len(got) else None
                if st and Path(st.get("file", "")).exists():
                    im = Image.open(st["file"]).convert("RGB").resize((tile_w, th))
                    sheet.paste(im, (x, y + head))
                    tt = f"{float(st.get('t', 0)):.1f}s"
                    ts.append(tt)
                    bw = int(d.textlength(tt, font=small)) + 10 if hasattr(d, "textlength") else 50
                    d.rectangle([x, y + head, x + bw, y + head + 20], fill=(0, 0, 0))
                    d.text((x + 5, y + head + 1), tt, fill=(255, 255, 255), font=small)
                else:
                    d.rectangle([x, y + head, x + tile_w, y + head + th], fill=(60, 20, 20))
                    d.text((x + 12, y + head + th // 2 - 10), "NOT RENDERED", fill=(255, 190, 190), font=font)
                    ts.append("missing")
            legend.append(f"sheet {k + 1}, row {r + 1}: {sc['id']} ({when}) — frames at {', '.join(ts)}")
        p = Path(f"{out_stem}_{k + 1}.jpg")
        sheet.save(p, quality=86)
        paths.append(p)
    return paths, legend


def _shows_text(board: dict, chk: dict) -> dict:
    """{shot id: "flashlight, .45 handgun"} — the named things a shot is meant to show (its "shows" + the validator's
    finds), for the contact sheet's row header"""
    out = {}
    try:
        for m in board.get("moments") or []:
            names = {str(x.get("id")): str(x.get("text") or "") for x in m.get("musts") or [] if isinstance(x, dict)}
            for s in m.get("scenes") or []:
                got = s.get("shows") or []
                got = [got] if isinstance(got, str) else got
                out[s["id"]] = [names.get(str(g).split(":")[-1], "") for g in got]
        for v in (chk.get("musts") or {}).values():
            for sid in v.get("shots") or []:
                out.setdefault(sid, []).append(str(v.get("text") or ""))
    except Exception:                                              # noqa: BLE001 - a header is never worth a failure
        return {}
    return {k: ", ".join(dict.fromkeys(x for x in v if x))[:90] for k, v in out.items()}


# ── v3: real photos inside the 3D sets (fern's dossier desk: the real portrait as a print on the desk) ──────────────
# photo_pool fetches real photos of the script's named people and places (only with look.threed.photos) into
# job/threed/assets/<sha1>.jpg; the director gets them as a PHOTOS block (storyboard.photos_text) and writes
# "photo": "<id>" on an archive.* prop; _video turns that into "src": "assets/<sha1>.jpg" and _render passes
# --assets job/threed/assets. The id ends in the file's sha1: no table to carry around, and a new photo is a new spec.
PHOTO_ID_RE = re.compile(r"([0-9a-f]{12})(?:\.jpe?g)?$")
PHOTO_STOP = {"the", "a", "an", "in", "on", "at", "and", "but", "or", "when", "then", "this", "that", "these", "those",
              "he", "she", "it", "they", "we", "you", "his", "her", "their", "our", "its", "there", "here", "after",
              "before", "by", "for", "from", "of", "to", "with", "as", "so", "if", "now", "today", "one", "two", "yet",
              "what", "who", "why", "how", "where", "every", "no", "not", "all", "some", "most", "only", "even"}
PHOTO_LINK = {"de", "da", "del", "der", "den", "van", "von", "la", "le", "al", "bin", "ibn", "of"}
PHOTO_TIME = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
              "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
PHOTO_RANK = {"private", "privates", "corporal", "sergeant", "lieutenant", "captain", "major", "colonel", "general",
              "admiral", "commander", "president", "representative", "senator", "governor", "secretary", "minister",
              "chancellor", "premier", "dr", "doctor", "professor", "agent", "officer", "pilot", "reichsführer"}
# a nationality is nobody's photo (NOCTURNE e2e 4 Oct 2026: "American" x3 put an Unsplash flag on the dossier desk)
PHOTO_DEMONYM = {"american", "americans", "german", "germans", "japanese", "british", "english", "french", "soviet",
                 "soviets", "russian", "russians", "italian", "italians", "norwegian", "norwegians", "polish", "czech",
                 "czechs", "slovak", "chinese", "korean", "koreans", "allied", "allies", "nazi", "nazis", "european",
                 "europeans", "western", "eastern", "jewish", "dutch", "belgian", "danish", "swedish", "spanish",
                 "canadian", "canadians", "australian", "australians", "austrian", "hungarian", "ukrainian", "israeli",
                 "arab", "arabs", "iranian", "iraqi", "vietnamese", "cuban", "mexican", "indian", "african", "asian"}


def _slug(text: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_") or "photo"


def _photo_subjects(title: str, sents: list, n: int = 6) -> list:
    """the named people and places of the script, most named first: runs of capitalised words ("Reinhard Heydrich",
    "Prague Castle") that punctuation or a possessive ends; a sentence's first word counts only when the script also
    capitalises it mid-sentence; inflected forms of one name (Kukliński / Kuklińskiego) count together; named at least
    twice (a name the title also says counts double); a name inside a longer one ("Heydrich") adds to it"""
    from collections import Counter
    punct = "\"'“”‘’„«»()[],.;:!?…"
    key = lambda name: " ".join(t.lower()[:6] for t in name.split())          # noqa: E731 - one name, any inflection
    toks = [str(text or "").split() for _, _, text in sents]
    mid = {re.sub(r"['’]s$", "", w.strip(punct)) for raw in toks for w in raw[1:] if w.strip(punct)[:1].isupper()}
    cnt, first, initial = Counter(), {}, Counter()
    for k, raw in enumerate(toks):
        run, at = [], 0

        def flush():
            while run and run[-1].lower() in PHOTO_LINK:
                run.pop()
            if not run:
                return
            while len(run) > 2 and run[0].lower() in PHOTO_RANK:
                run.pop(0)                        # "Privates George Elliott" / "Lieutenant Kermit Tyler": the person
            name = " ".join(run)
            if len(run) == 1 and (run[0].lower() in PHOTO_TIME or run[0].lower() in PHOTO_DEMONYM or len(run[0]) < 3):
                return                            # "December", "SS": not a photo of anyone
            if len(run) == 1 and at == 0:
                initial[name] += 1                # "Gabcik carries...": decided below, by the rest of the script
                first.setdefault(name, k)
                return
            cnt[name] += 1
            first.setdefault(name, k)
        for j, tok in enumerate(raw):
            w0 = tok.strip(punct)
            w = re.sub(r"['’]s$", "", w0)
            ends = tok.rstrip("\"'“”‘’»)]")[-1:] in (",", ".", ";", ":", "!", "?", "…") or w != w0
            cap = (w[:1].isupper() and w.lower() not in _NOT_NAMES
                   and (j > 0 or (w in mid and w.lower() not in PHOTO_STOP)))
            if cap and run and (w.isupper() or run[-1].isupper()) and len(w) > 1:
                flush()                           # an acronym is a name of its own: "CIA Benjamin Fischer" is two
                run = []
            if cap or (run and w.lower() in PHOTO_LINK):
                if not run:
                    at = j
                run.append(w)
                if ends:                          # "In London, Jozef Gabcik" / "Heydrich's Mercedes": two things
                    flush()
                    run = []
            else:
                flush()
                run = []
        flush()
    for w, c in initial.items():                  # a first word the script also names elsewhere
        if any(key(w) in key(x).split() for x in cnt):
            cnt[w] += c
    groups = {}
    for name in cnt:
        groups.setdefault(key(name), []).append(name)
    merged, firsts = Counter(), {}
    for names in groups.values():
        best = max(names, key=lambda x: (cnt[x], -len(x)))
        merged[best] = sum(cnt[x] for x in names)
        firsts[best] = min(first.get(x, 0) for x in names)
    cnt, first = merged, firsts
    tkeys = {t.lower()[:6] for t in re.findall(r"\w+", str(title or ""))}
    for name in list(cnt):
        if all(t.lower()[:6] in tkeys for t in name.split()):
            cnt[name] *= 2
    names = sorted(cnt, key=lambda x: (-len(x.split()), -cnt[x]))
    for short in sorted(cnt, key=lambda x: len(x.split())):
        sw = set(key(short).split())
        host = next((x for x in names if x != short and len(x.split()) > len(short.split())
                     and sw <= set(key(x).split()) and cnt.get(x)), None)
        if host:
            cnt[host] += cnt.pop(short)
    keep = [x for x in cnt if cnt[x] >= 2]
    if len(keep) < int(n):                        # a short script names each person once (NOCTURNE e2e, 4 Oct 2026: a
        keep += [x for x in cnt if cnt[x] == 1 and len(x.split()) >= 2 and x not in keep]   # 1-min video had none):
    keep.sort(key=lambda x: (-cnt[x], first.get(x, 0), x))  # the full names said once top it up, in story order
    keep = [x for x in keep if x.lower() not in PHOTO_NOT_SUBJECT]   # FILM 2: a country / bloc / agency is no portrait
    return keep[:max(0, int(n))]


_YEAR_TENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
              "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
              "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_YEAR_ONES = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}


def _story_year(title: str, sents: list) -> str:
    """the first year the title or the narration states ("1941", "nineteen forty-one" -> "1941"), "" when none: the
    photo searches ask for the story's own era, so a 1941 dossier gets 1941 prints, not today's colour photos"""
    text = " ".join([str(title or "")] + [str(t or "") for _, _, t in sents or []])
    d = re.search(r"\b(1[5-9]\d\d|20[0-4]\d)s?\b", text)
    m = re.search(r"\b(eighteen|nineteen|twenty)[- ](hundred|oh[- ](?:" + "|".join(_YEAR_ONES) + r")|(?:"
                  + "|".join(_YEAR_TENS) + r")(?:[- ](?:" + "|".join(_YEAR_ONES) + r"))?)\b", text, re.I)
    if d and (not m or d.start() < m.start()):    # whichever the story says first ("June sixth, nineteen forty-four"
        return d.group(1)                         # beats a closing "replaced in 1994")
    if not m:
        return ""
    head, tail = _YEAR_TENS[m.group(1).lower()], m.group(2).lower().replace("-", " ").split()
    if tail[0] == "hundred":
        low = 0
    elif tail[0] == "oh":
        low = _YEAR_ONES.get(tail[1], 0)
    else:
        low = _YEAR_TENS.get(tail[0], 0) + (_YEAR_ONES.get(tail[1], 0) if len(tail) > 1 else 0)
    return str(head * 100 + low)


def _photofx_known(job: Path) -> list:
    """[(query, pick)] — the real photos PHOTO FX already picked for this job (job/photofx/**/photos.json) and our own
    earlier picks (job/threed/photos/*/photos.json)"""
    out = []
    for f in sorted(list(job.glob("photofx/**/photos.json")) + list(job.glob("threed/photos/*/photos.json"))):
        try:
            got = json.loads(f.read_text(encoding="utf-8"))
            picks = [p for p in got.get("picks") or [] if isinstance(p, dict) and Path(str(p.get("photo"))).exists()]
        except (OSError, ValueError, AttributeError):
            continue
        if picks:
            out.append((str(got.get("query") or "").lower(), picks[0]))
    return out


def _commons_photo(photofx, subject: str, folder: Path, mono: bool = False):
    """a Wikimedia Commons photo whose file title names the subject (its whole name as written: "George Elliott" is
    not "George Edward Post - Elliott & Fry", a Victorian studio — NOCTURNE e2e 4 Oct 2026; a one-word subject: that
    word), or None"""
    want = f" {_slug(subject).replace('_', ' ')} "
    for c in photofx.commons_search(subject, n=6) or []:
        t = str(c.get("title") or "")
        if want not in f" {_slug(t).replace('_', ' ')} " or \
                re.search(r"recolou?r|coloui?ri[sz]|esrgan|upscal|\bai\b|restored", t, re.I):
            continue                              # another person, or a derivative (recoloured, AI-upscaled)
        try:
            p = photofx.fetch_image(c, folder / "commons.jpg", min_side=400)
        except Exception:                                          # noqa: BLE001
            p = None
        if p and mono and _colourful(Path(str(p))) > PHOTO_COLOUR_MAX:
            continue                              # FILM 2: an old story wants the period print, not a colour copy
        if p:
            return {"photo": str(p), "source": c.get("source") or "commons.wikimedia.org",
                    "title": c.get("title") or "", "url": c.get("url") or ""}
    return None


def _colourful(path: Path) -> float:
    """Hasler-Suesstrunk colourfulness of a photo (B&W ~0-5, sepia ~8-15, a colour / colourised copy 25+); 0 on error"""
    try:
        from PIL import Image
        import numpy as np
        a = np.asarray(Image.open(path).convert("RGB").resize((96, 96)), dtype=np.float32)
        rg, yb = a[..., 0] - a[..., 1], 0.5 * (a[..., 0] + a[..., 1]) - a[..., 2]
        return float(np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean()))
    except Exception:                                              # noqa: BLE001 - unknown: never a reason to drop it
        return 0.0


PHOTO_COLOUR_MAX = 18.0           # FILM 1 (5 Oct 2026): a pre-1960 story's print above this is a colourised / modern copy
# FILM 2 (5 Oct 2026): a photo PHOTO FX found on a museum / agency / encyclopaedia page is not ours to show (the U-2 run took
# a Richard Avedon portrait of Eisenhower from moma.org and a britannica.com TV still): Wikimedia Commons instead
PHOTO_UNFREE = re.compile(r"(moma\.org|britannica\.com|gettyimages|getty\.|alamy|shutterstock|istockphoto|apimages|\bap\.org|"
                          r"apnews|corbis|granger|bridgeman|reuters|life\.com|nytimes|magnumphotos|artsy\.net|christies|"
                          r"sothebys|dreamstime|depositphotos|123rf|pond5|stockphoto|newscom|zuma|sciencephoto|mediastorehouse)", re.I)
# a NOCTURNE film (look.threed.films) shows only prints from hosts whose files are free to show (Wikimedia / the
# Wikipedias, government archives, NASA, the Smithsonian, Europeana, the Dutch Nationaal Archief, the Bundesarchiv
# on Commons): run 2 of the U-2 film got Abel from rbth.com (an AP wire photo)
PHOTO_FREE_HOST = re.compile(r"(wikimedia\.org|wikipedia\.org|\.gov\b|\.gov/|\.mil\b|\.mil/|loc\.gov|archives\.gov|nasa\.gov|si\.edu|"
                             r"europeana\.eu|nationaalarchief\.nl|bundesarchiv\.de|flickr\.com/commons|archive\.org|picryl\.com)", re.I)
# ... and a country, a bloc or an agency is no portrait ("Soviet Union" came back as a Brezhnev portrait)
PHOTO_NOT_SUBJECT = {"soviet union", "united states", "great britain", "united kingdom", "west germany", "east germany",
                     "soviet territory", "supreme soviet", "nazi germany", "third reich", "red army", "soviet army",
                     "united nations", "central intelligence agency", "central intelligence agency u-two", "ussr", "usa",
                     "the west", "the east", "iron curtain", "cold war", "world war", "second world war", "first world war"}


def photo_pool(engine, job: Path, title: str, sents: list, cfg: dict = None, catalog: dict = None) -> dict:
    """v3: real photos of the script's named people and places for the archive.* props -> {id: {file, caption,
    subject, source, url}}, the files in job/threed/assets/<sha1>.jpg (+ photos.json). Nothing unless look.threed.photos
    asks for it. A photo PHOTO FX already picked for the subject is reused, else photofx.source_photos (Claude picks it),
    else Wikimedia Commons when the file's title names the subject."""
    cfg = cfg or {}
    if not cfg.get("photos"):
        return {}
    if catalog is not None and not any(str(k).startswith("archive.") for k in ((catalog or {}).get("kinds") or {})):
        _say(engine, "photos — this engine has no archive.* kinds yet (the v3 update): no photos fetched")
        return {}
    want = _photo_subjects(title, sents, int(cfg.get("photos_max") or 6))
    if not want:
        _say(engine, "photos — the script names nobody twice: no photos")
        return {}
    try:
        import photofx
    except Exception as e:                                        # noqa: BLE001 - PHOTO FX is a DLC
        _say(engine, f"photos — PHOTO FX is not installed ({type(e).__name__}): no photos")
        return {}
    root = job / "threed"
    adir = root / "assets"
    known = _photofx_known(job)
    year = _story_year(title, sents)              # the story's era in every search ("Kermit Tyler 1941 photograph")
    out = {}
    for subj in want:
        folder = root / "photos" / _slug(subj)[:40]
        pick = next((p for q, p in known if subj.lower() in q), None)
        if pick is None:
            try:
                got = photofx.source_photos(engine, subj, f"{subj} {year} photograph" if year else f"{subj} photograph", folder, n=1)
                pick = got[0] if got else None
            except Exception as e:                                # noqa: BLE001 - one subject without a photo
                engine.log(f"  3D photos: {subj!r} — {type(e).__name__}: {str(e)[:100]}")
        if pick is not None and (PHOTO_UNFREE.search(f"{pick.get('source') or ''} {pick.get('url') or ''}")
                                 or (cfg.get("films") and not PHOTO_FREE_HOST.search(f"{pick.get('source') or ''} {pick.get('url') or ''}"))):
            engine.log(f"  3D photos: {subj!r} — the pick comes from {str(pick.get('source') or '')[:40]} (a museum / agency page, "
                       f"not free to show): Wikimedia Commons instead")
            pick = None
        old = bool(year) and int(year) < (1970 if cfg.get("films") else 1960)   # FILM 2: a NOCTURNE film to 1969
        if pick is not None and old and _colourful(Path(str(pick.get("photo")))) > PHOTO_COLOUR_MAX:
            engine.log(f"  3D photos: {subj!r} — the pick is in colour (a colourised or modern copy of a {year} subject): "
                       f"an original from Wikimedia Commons instead")
            pick = None
        if pick is None and len(subj.split()) >= 2:
            # FILM 1 (5 Oct 2026): never for a one-word subject — "Japan" came back as a 2001 Ginza glass facade after
            # Claude had refused every photo of it; a country, a ship's bare name or a city is no portrait
            pick = _commons_photo(photofx, subj, folder, **({"mono": True} if old and cfg.get("films") else {}))
            if pick is not None and old and _colourful(Path(str(pick.get("photo")))) > PHOTO_COLOUR_MAX:
                pick = None
        if not pick:
            continue
        path = Path(str(pick.get("photo")))
        try:
            data = path.read_bytes()
        except OSError:
            continue
        sha = hashlib.sha1(data).hexdigest()[:12]
        dest = adir / f"{sha}.jpg"
        if not dest.exists():
            adir.mkdir(parents=True, exist_ok=True)
            try:
                if data[:2] == b"\xff\xd8":
                    dest.write_bytes(data)
                else:
                    photofx.load_rgb(path).save(dest, "JPEG", quality=92)
            except Exception as e:                                # noqa: BLE001
                engine.log(f"  3D photos: {subj!r} not copied — {str(e)[:80]}")
                continue
        src = str(pick.get("source") or "")
        out[f"{_slug(subj)[:28]}_{sha}"] = {"file": dest.name, "subject": subj, "source": src,
                                            "url": str(pick.get("url") or ""),
                                            "caption": subj + (f" ({src}: {str(pick.get('title') or '')[:70]})" if src else "")}
    if out:
        try:
            (adir / "photos.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    _say(engine, f"photos — {len(out)} real photo(s) for the archive props"
                 + (f": {', '.join(v['subject'] for v in out.values())}" if out else f" (looked for {', '.join(want)})"))
    return out


def photos_block(photos: dict) -> str:
    """the director's PHOTOS block (storyboard.photos_text when the director has it; the same text here so an older
    storyboard.py still gets it, appended to the prompt)"""
    if not photos:
        return ""
    films = {k: v for k, v in photos.items() if isinstance(v, dict) and v.get("film")}
    if films:                                     # FILM 2: film_pool's newsreels get their own FILMS block
        rest = {k: v for k, v in photos.items() if k not in films}
        return "\n\n".join(x for x in (photos_block(rest) if rest else "", films_text(films)) if x)
    if hasattr(SB, "photos_text"):
        return SB.photos_text(photos)
    rows = "\n".join(f"  {k} — {str((v or {}).get('caption') or '')[:160]}" for k, v in photos.items())
    return ("PHOTOS — real archival photographs of this story's people and places, ready for the archive.* kinds (desk\n"
            "prints, a pinned wall, a frame, a photo relief). Use one by its id: \"photo\": \"<id>\" where the kind takes "
            "\"src\"\n(Frontier puts the file in). A real face comes ONLY from these photos, never from a 3D figure; a "
            "photo is a print\nlying or hanging in the world (never pasted flat over the frame, never full screen).\n" + rows)


def _photo_src(o) -> None:
    """v3: every {"photo": "<id>"} in a scene spec -> {"src": "assets/<sha1>.jpg"} (in place); anything else untouched.
    FILM 2: every {"newsreel": "<id>"} -> {"src": "assets/films/<id>/", "fps": 24} (film_pool's frame sequences)"""
    if isinstance(o, dict):
        nr = o.get("newsreel")
        if isinstance(nr, str) and not o.get("src"):
            nid = nr.strip().lower().replace("films/", "").strip("/")
            if FILM_ID_RE.match(nid):
                o.pop("newsreel", None)
                o["src"] = f"assets/films/{nid}/"
                o.setdefault("fps", FILM_POOL_FPS)
        ph = o.get("photo")
        if isinstance(ph, str) and not o.get("src"):
            m = PHOTO_ID_RE.search(ph.strip().lower())
            if m:
                o.pop("photo", None)
                o["src"] = f"assets/{m.group(1)}.jpg"
        for v in list(o.values()):
            _photo_src(v)
    elif isinstance(o, list):
        for v in o:
            _photo_src(v)


# ── the whole 3D of one video ─────────────────────────────────────────────────────────────────────────────────────────
# ── FILM 2 (5 Oct 2026): real newsreel INSIDE the 3D (FILMS) ──────────────────────────────────────────────────────────
# The NOCTURNE U-2 film came back with 0 real clips (the footage step's archive searches missed every Universal Newsreel
# about the incident), so the video had no real film at all. The engine plays a real frame sequence on a period screen
# (archive.tv / archive.screen / archive.projector, the film cookbook's D41), and the director already knows how to
# stage one — it only lacked the sequences. film_pool finds public-domain newsreels ABOUT the story's own people and
# events on the Internet Archive (the title's words and the photo subjects, in the story's years), lets Claude pick
# 1-2 clean shots per film from a contact sheet (a named person or the event itself; never a title card, lettering or
# a cut inside), and cuts each into job/threed/assets/films/<id>/0001.jpg... A shot this job's footage already shows
# is never taken (never repeat footage). Off unless look.threed.films (NOCTURNE): every other look is unchanged.
FILM_POOL_FILMS = 5               # newsreels watched at most
FILM_POOL_MB = 80.0               # the largest file downloaded
FILM_POOL_STEP = 1.0              # contact sheet: one frame a second
FILM_POOL_FPS = 24
FILM_POOL_W = 640                 # the engine decodes <= 960 px; a screen in the frame never needs more
FILM_ID_RE = re.compile(r"^[a-z0-9_]{3,40}$")
_FILM_PLACE = {"union", "states", "kingdom", "bridge", "river", "city", "station", "square", "sea", "castle", "harbor",
               "harbour", "island", "islands", "street", "palace", "house", "field", "base", "bay", "canal", "lake", "camp"}
_FILM_STOP = {"the", "a", "an", "of", "and", "at", "on", "in", "to", "who", "how", "why", "what", "that", "this", "his",
              "her", "their", "nobody", "down", "feet", "shot", "caught", "fooled", "dead", "man", "last", "first",
              "secret", "story", "night", "day", "every", "into", "from", "with", "was", "were", "is", "are"}


def _film_terms(title: str, subjects: list) -> list:
    """the archive search terms of a story: the title's own hard words (U-2, Khrushchev, Mincemeat; not "Shot Down")
    and the surname / the whole name of each photo subject"""
    out = []
    for w in re.findall(r"[A-Za-z][\w'-]*", str(title or "")):
        lw = w.lower().strip("'")
        if lw in _FILM_STOP or len(lw) < 3 and not re.search(r"\d", w):
            continue
        if re.search(r"\d", w) or w[0].isupper():
            out.append(w.strip("'"))
    for s in subjects or []:
        toks = [t for t in re.findall(r"[A-Za-z][\w'-]+", str(s)) if t.lower() not in _FILM_STOP]
        if not toks:
            continue
        person = 2 <= len(toks) <= 3 and toks[0][0].isupper() and toks[-1].lower() not in _FILM_PLACE
        out.append(toks[-1] if person else " ".join(toks))
    seen, res = set(), []
    for t in out:
        k = t.lower()
        if k not in seen and k not in PHOTO_DEMONYM:
            seen.add(k)
            res.append(t)
    return res[:8]


def _film_search(term: str, year: int, rows: int = 25) -> list:
    """public-domain / CC films on the Internet Archive whose TITLE has the term, made within the story's years"""
    import urllib.parse
    import archiveorg
    q = (f'title:("{term}") AND mediatype:(movies) AND year:[{year - 1} TO {year + 3}] AND NOT identifier:(youtube-*) '
         + " ".join(f"AND NOT collection:({c})" for c in archiveorg.SKIP_COLLECTIONS)
         + " AND licenseurl:(*publicdomain* OR *creativecommons*)")
    p = {"q": q, "rows": rows, "page": 1, "output": "json", "sort[]": "downloads desc"}
    url = f"{archiveorg.SEARCH}?" + urllib.parse.urlencode(p) + "".join(f"&fl[]={x}" for x in ("identifier", "title", "year", "licenseurl", "collection"))
    try:
        docs = archiveorg._get(url)["response"]["docs"]
    except Exception:                                              # noqa: BLE001 - a search is never worth the video
        return []
    out = []
    for d in docs:
        lic, head = str(d.get("licenseurl") or ""), str(d.get("title") or "")
        if not archiveorg.free_licence(lic) or archiveorg.JUNK.search(head) or archiveorg.TALK.search(head):
            continue
        out.append({"identifier": str(d.get("identifier")), "title": head[:120], "year": str(d.get("year") or "")[:4]})
    return out


def _film_sheet(src: Path, dur: float, out: Path, step: float = FILM_POOL_STEP) -> list:
    """contact sheets of a film (one frame every `step` s, each stamped with its second) -> [jpg, ...] (<= 60 frames each)"""
    from PIL import Image, ImageDraw, ImageFont
    tmp = out.parent / (out.stem + "_f")
    tmp.mkdir(parents=True, exist_ok=True)
    subprocess.run(["nice", "-n", "10", "ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", f"fps={1 / step},scale=240:-2",
                    "-threads", "2", str(tmp / "f_%04d.jpg")], check=False, timeout=600)
    fs = sorted(tmp.glob("f_*.jpg"))
    sheets = []
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 18)
    except OSError:
        font = ImageFont.load_default()
    for k in range(0, len(fs), 60):
        part = fs[k:k + 60]
        im0 = Image.open(part[0]); tw, th = im0.size
        cols = 10; rows = (len(part) + cols - 1) // cols
        sh = Image.new("RGB", (cols * (tw + 2), rows * (th + 2)), (10, 10, 10)); dr = ImageDraw.Draw(sh)
        for i, f in enumerate(part):
            x, y = (i % cols) * (tw + 2), (i // cols) * (th + 2)
            sh.paste(Image.open(f).convert("RGB"), (x, y))
            t = (k + i) * step + step / 2
            dr.rectangle([x + 2, y + 2, x + 62, y + 24], fill=(0, 0, 0)); dr.text((x + 5, y + 3), f"{t:.0f}s", fill=(255, 230, 0), font=font)
        p = out.with_name(f"{out.stem}_{k // 60}.jpg"); sh.save(p, quality=80); sheets.append(p)
    shutil.rmtree(tmp, ignore_errors=True)
    return sheets


def _film_cuts(src: Path, t0: float, t1: float) -> list:
    """the picture cuts inside [t0, t1] (ffmpeg's scene score), as seconds"""
    r = subprocess.run(["nice", "-n", "10", "ffmpeg", "-v", "info", "-ss", f"{max(0.0, t0):.2f}", "-t", f"{t1 - t0:.2f}", "-i", str(src),
                        "-vf", "select='gt(scene,0.32)',showinfo", "-an", "-f", "null", "-"], capture_output=True, text=True, timeout=120)
    return [t0 + float(m) for m in re.findall(r"pts_time:([\d.]+)", r.stderr or "")]


def _film_used(job: Path) -> list:
    """(identifier, t0, t1) of every archive.org window this job's footage already placed (never repeat footage)"""
    out = []
    for f in (job / "clips.json", job / "youtube" / "clips.json"):
        try:
            rows = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for r in rows if isinstance(rows, list) else rows.values() if isinstance(rows, dict) else []:
            if not isinstance(r, dict):
                continue
            vid = str(r.get("id") or r.get("vid") or r.get("video") or "")
            if vid.startswith("ia:"):
                try:
                    a = float(r.get("start") or r.get("t0") or 0.0); b = float(r.get("end") or r.get("t1") or a + 10.0)
                except (TypeError, ValueError):
                    a, b = 0.0, 1e9
                out.append((vid[3:].split("/")[0], a, b))
    return out


def _film_parse(raw: str) -> list:
    m = re.search(r"\{.*\}", str(raw or ""), re.S)
    try:
        got = json.loads(m.group(0)) if m else {}
    except ValueError:
        got = {}
    picks = got.get("picks") if isinstance(got, dict) else None
    return [p for p in picks or [] if isinstance(p, dict)]


def film_pool(engine, job: Path, title: str, sents: list, cfg: dict = None, catalog: dict = None,
              subjects: list = None) -> dict:
    """FILMS for the 3D's screens -> {id: {film: True, dir, frames, seconds, subject, shows, source, url, caption}},
    the frames in job/threed/assets/films/<id>/ (+ films.json). {} unless look.threed.films asks for it and the engine
    has a screen kind; {} when the story states no year (a newsreel is only proof in its own era)"""
    cfg = cfg or {}
    want = int(cfg.get("films") or 0)
    if want <= 0:
        return {}
    kinds = (catalog or {}).get("kinds") or {}
    if catalog is not None and not any(k in kinds for k in ("archive.tv", "archive.screen", "archive.projector")):
        _say(engine, "films — this engine has no screen kinds (archive.tv / screen / projector): no newsreels fetched")
        return {}
    root = job / "threed"
    adir = root / "assets" / "films"
    cache = root / "assets" / "films.json"
    try:
        got = json.loads(cache.read_text(encoding="utf-8"))
        if got and all((adir / k).is_dir() for k in got):
            _say(engine, f"films — cached ({len(got)} newsreel shot(s))")
            return got
    except (OSError, ValueError):
        pass
    year = _story_year(title, sents)
    if not year:
        _say(engine, "films — the story states no year: no newsreels")
        return {}
    y = int(year)
    subj = list(subjects or _photo_subjects(title, sents, int(cfg.get("photos_max") or 6)))
    terms = _film_terms(title, subj)
    used = _film_used(job)
    cands, seen = [], set()
    for term in terms:
        for c in _film_search(term, y):
            if c["identifier"] in seen:
                continue
            seen.add(c["identifier"])
            head = c["title"].lower()
            hits = sum(1 for t in terms if t.lower() in head)
            try:
                gap = abs(int(c["year"]) - y)
            except ValueError:
                gap = 3
            cands.append((-hits, gap, c))
    cands.sort(key=lambda x: (x[0], x[1]))
    import urllib.parse
    import urllib.request
    import archiveorg
    src_dir = root / "films_src"
    src_dir.mkdir(parents=True, exist_ok=True)
    out, n_films, per_subj = {}, 0, {}
    names = ", ".join(subj[:6])
    for _, _, c in cands:
        if n_films >= FILM_POOL_FILMS or len(out) >= want:
            break
        det = archiveorg.details(c["identifier"], min_height=min(int(cfg.get("archive_min_height") or 360), 288), max_seconds=600)
        if not det or float(det.get("size_mb") or 0) > FILM_POOL_MB:
            continue
        src = src_dir / f"{c['identifier'][:60]}.mp4"
        if not src.exists():
            try:
                urllib.request.urlretrieve(f"https://archive.org/download/{c['identifier']}/{urllib.parse.quote(det['file'])}", str(src))
            except Exception as e:                                 # noqa: BLE001 - one film less
                engine.log(f"  3D films: {c['identifier']} not downloaded — {str(e)[:80]}")
                src.unlink(missing_ok=True)
                continue
        n_films += 1
        dur = engine_dur(str(src)) or float(det.get("seconds") or 0)
        if dur < 3:
            continue
        sheets = _film_sheet(src, dur, root / "films_src" / f"sheet_{_slug(c['identifier'])[:30]}")
        prompt = (f"These contact sheets are frames of the public-domain newsreel \"{c['title']}\" ({c['year']}), one frame every "
                  f"{FILM_POOL_STEP:.0f} s, each stamped with its time in seconds (the film is {dur:.0f} s long). Our documentary: "
                  f"\"{title}\". Named in its narration: {names}.\n"
                  f"Pick at most 2 stretches of 2.5-4 s that EACH show ONE continuous shot (no cut inside it) of a named person "
                  f"(the face or the figure clearly readable) or of the named event / thing itself (the wreckage, the session, the "
                  f"aircraft, the bridge, the trial), filmed at the time. NEVER a stretch with a title card, a caption, a map, "
                  f"lettering or numbers burned into the picture, a presenter talking to the camera, black / blank / blurred "
                  f"frames, or a person you cannot name from the list."
                  + (f" Already in the pool: {', '.join(f'{k} x{n}' for k, n in per_subj.items())} — prefer the OTHER named people and "
                     f"events (another person, the event itself, the place)." if per_subj else "") + "\n"
                  f"Reply with JSON only: {{\"picks\": [{{\"t0\": <s>, \"t1\": <s>, \"subject\": \"<who or what, from the list>\", "
                  f"\"shows\": \"<what the shot shows, 8-15 words>\"}}]}} — or {{\"picks\": []}} when nothing qualifies.")
        try:
            picks = _film_parse(_look(engine, prompt, [str(s) for s in sheets], cfg.get("model") or MODEL, 1500))
        except Exception as e:                                     # noqa: BLE001
            engine.log(f"  3D films: {c['identifier']} — no pick ({str(e)[:80]})")
            picks = []
        for p in picks[:2]:
            try:
                t0, t1 = float(p.get("t0")), float(p.get("t1"))
            except (TypeError, ValueError):
                continue
            sk = str(p.get("subject") or "").strip().lower()
            if sk and per_subj.get(sk, 0) >= max(1, (want + 1) // 2):
                engine.log(f"  3D films: {c['identifier']} {t0:.1f}-{t1:.1f} s — {p.get('subject')} already has {per_subj[sk]} shot(s) — skipped")
                continue
            t0, t1 = max(0.0, t0), min(dur - 0.1, t1)
            if t1 - t0 < 2.0:
                continue
            if any(i == c["identifier"] and a < t1 and t0 < b for i, a, b in used):
                engine.log(f"  3D films: {c['identifier']} {t0:.1f}-{t1:.1f} s is already in this video's footage — skipped")
                continue
            cuts = [x for x in _film_cuts(src, t0, t1 + 0.1) if t0 + 0.1 < x]      # a cut at either end trims it
            if cuts:                                               # keep the longest stretch between the cuts
                edges = sorted([t0] + [min(x, t1) for x in cuts] + [t1])
                a, b = max(zip(edges, edges[1:]), key=lambda e: e[1] - e[0])
                if b - a < 2.0:
                    engine.log(f"  3D films: {c['identifier']} {t0:.1f}-{t1:.1f} s cuts inside ({len(cuts)}) — skipped")
                    continue
                t0, t1 = a + 0.04, b - 0.04
            t1 = min(t1 - 0.06, t0 + 4.0)
            ident = c["identifier"]
            fid = f"{_slug(str(p.get('subject') or c['title']))[:20].strip('_')}_{hashlib.sha1(f'{ident}{t0:.2f}'.encode()).hexdigest()[:8]}"
            d = adir / fid
            d.mkdir(parents=True, exist_ok=True)
            subprocess.run(["nice", "-n", "10", "ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-i", str(src),
                            "-vf", f"fps={FILM_POOL_FPS},scale={FILM_POOL_W}:-2", "-q:v", "4", "-threads", "2", str(d / "%04d.jpg")],
                           check=False, timeout=300)
            n = len([f for f in d.glob("*.jpg") if not f.name.startswith("._")])   # exFAT: no ._ twins
            if n < FILM_POOL_FPS * 2:
                shutil.rmtree(d, ignore_errors=True)
                continue
            shows = str(p.get("shows") or "")[:120]
            out[fid] = {"film": True, "dir": f"films/{fid}/", "frames": n, "seconds": round(n / FILM_POOL_FPS, 2),
                        "subject": str(p.get("subject") or "")[:60], "shows": shows, "source": c["identifier"],
                        "url": f"https://archive.org/details/{c['identifier']}", "t0": round(t0, 2), "t1": round(t1, 2),
                        "caption": f"{str(p.get('subject') or '')[:50]}: {shows} — real newsreel \"{c['title'][:70]}\" ({c['year']}), "
                                   f"{n / FILM_POOL_FPS:.1f} s"}
            per_subj[sk] = per_subj.get(sk, 0) + 1
            if len(out) >= want:
                break
    shutil.rmtree(src_dir, ignore_errors=True)           # the downloads are not kept (the T7 is small); the cut frames are
    if out:
        adir.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    _say(engine, f"films — {len(out)} real newsreel shot(s) for the 3D's screens"
                 + (": " + "; ".join(f"{v['subject']} ({v['seconds']:.1f} s)" for v in out.values()) if out
                    else f" (searched: {', '.join(terms)})"))
    return out


FILMS_HEAD = ("FILMS: real newsreel shots of this story's OWN people and events (public domain, filmed at the time), cut as\n"
              "frame sequences the 3D plays: FULL FRAME as an archival burst (D46: archive.screen filmed square-on, grade\n"
              "archive_bw, 1.5-2 s, a negative flash each side — the sample's bursts) or on a period screen in a world (D41:\n"
              "archive.tv = a console TV in a dark room, the world watching; archive.screen = a screen glowing in a dark hall;\n"
              "archive.projector = the beam, dust, empty chairs). Use one by its id on that object: \"newsreel\": \"<id>\"\n"
              "(Frontier puts the frames in; it plays from the shot's start at 24 fps and holds its last frame — keep the shot\n"
              "no longer than the film). Each newsreel ONCE in the whole video. This is the video's real film: put each on the\n"
              "line that names its person or event (R9 PROOF IS REAL).")


def films_text(films: dict) -> str:
    rows = [f"  newsreel {k} : {str((v or {}).get('caption') or '')[:170]}" for k, v in (films or {}).items()]
    return (FILMS_HEAD + "\n" + "\n".join(rows)) if rows else ""


def _all_scenes(board: dict) -> list:
    return [s for m in board["moments"] for s in m["scenes"]]


def _video(board: dict, sub=None, preset=None) -> dict:
    """the engine's video.json of a board; `preset`: the video's look preset (autostyle v2, look.threed.preset), stamped
    on every scene as look.preset (documentary / None = nothing stamped: today's json, today's cache keys)"""
    scenes = []
    p = SB.look_id(preset) if hasattr(SB, "look_id") else ""
    for s in _all_scenes(board):
        s = SB.render_spec(s)                     # the director's notes (scale, beat, pov, power) stay out of the engine
        _photo_src(s)                             # v3: "photo": "<id>" -> "src": "assets/<sha1>.jpg" (none: unchanged)
        if (s.get("transition") or {}).get("in") == "dissolve":
            old = float(s["dur"])                 # its first XF s lie under the cross-fade (then/now): render XF longer
            s["dur"] = round(old + XF, 3)
            _extend_keys(s, old, s["dur"])        # and keep the camera moving through the added time
        if sub:
            s.setdefault("render", {})["sub"] = int(sub)
        if p:
            s.setdefault("look", {})["preset"] = p
        scenes.append(s)
    return {"cast": board.get("cast", []), "scenes": scenes}


KEY_VALS = ("alt", "look_h", "fov")
KEY_PAIRS = ("at", "look_at", "pos", "look")


def _extend_keys(s: dict, old: float, new: float) -> None:
    """a scene rendered longer than it was designed (a dissolve's overlap) keeps its camera moving: `keys` that end at
    the old length get one more key at the new length, continuing the last segment at the same velocity (the framing
    keeps its pace; a camera that stopped at the old end failed QA as 'still' and fell back to a high flyover). Keys
    without times are spaced over the whole render by the engine and need nothing."""
    cam = s.get("camera") or {}
    ks = [k for k in cam.get("keys") or [] if isinstance(k, dict)]
    if cam.get("move") != "keys" or len(ks) < 2 or new <= old or not all(isinstance(k.get("t"), (int, float)) for k in ks):
        return
    ks = sorted(ks, key=lambda k: float(k["t"]))
    a, b = ks[-2], ks[-1]
    ta, tb = float(a["t"]), float(b["t"])
    if tb < old - 0.05 or tb - ta < 1e-3:
        return                                    # the director stopped the camera early on purpose: leave it
    f = (new - tb) / (tb - ta)
    k = {"t": round(new, 3)}
    for key in KEY_PAIRS:
        if isinstance(b.get(key), (list, tuple)) and isinstance(a.get(key), (list, tuple)) and len(a[key]) == len(b[key]):
            k[key] = [round(float(y) + (float(y) - float(x)) * f, 3) for x, y in zip(a[key], b[key])]
        elif key in b:
            k[key] = b[key]
    for key in KEY_VALS:
        if isinstance(b.get(key), (int, float)):
            va = float(a[key]) if isinstance(a.get(key), (int, float)) else float(b[key])
            k[key] = round(float(b[key]) + (float(b[key]) - va) * f, 3)
    if "fov" in k:
        k["fov"] = max(12.0, min(90.0, k["fov"]))
    if "alt" in k:
        k["alt"] = max(float(b.get("alt", 0.5)) * 0.5, k["alt"])      # never dive into the ground or the sea
    cam["keys"] = ks + [k]


def _scene_words(board: dict, sents: list) -> dict:
    """the words spoken under each shot: exact from the moment's word clock (2-5 s shots cut inside sentences),
    else the sentences that overlap it"""
    out = {}
    for m in board["moments"]:
        t = m["t0"]
        ws = m.get("words") or []
        for s in m["scenes"]:
            if ws:
                out[s["id"]] = " ".join(w for w, a in ws if t - 0.05 <= float(a) < t + s["dur"] - 0.05)
            else:
                out[s["id"]] = _words_in(sents, t, t + s["dur"])
            t += s["dur"]
    return out


def _spare_clips(engine, job: Path, cfg: dict):
    """how many placed real clips are left over for the director's footage slots: clips whose sentence is neither one
    archive_reserve kept (threed/archive.json) nor in the cold open (archive_after_s); None when it cannot be told.
    A slot with no clip for its words is covered by make_video HOLDING the 3D around it (a frozen frame for seconds:
    the FDR slot of the NOCTURNE e2e video, 4 Oct 2026)"""
    try:
        line_at = engine._footage_lines(job) or {}
    except Exception:                                              # noqa: BLE001 - unknown: slots as before
        return None
    kept = []
    try:
        arch = json.loads((Path(job) / "threed" / "archive.json").read_text(encoding="utf-8"))
        kept = [(float(x["t0"]) - 0.6, float(x["t1"])) for x in arch.get("spans") or []]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    after = float(cfg.get("archive_after_s") or 0.0)
    n = 0
    for t in line_at.values():
        try:
            t = float(t)
        except (TypeError, ValueError):
            continue
        if t >= after and not any(a <= t <= b for a, b in kept):
            n += 1
    return n


def _treatment(engine, job: Path, title: str, moments: list, sents: list, context: str, cfg: dict, catalog: dict,
               force: bool, notes: str = "", photos: dict = None, foot: bool = False, style: str = "") -> dict:
    """FILM looks (NOCTURNE): the film's treatment — one small Claude call before the storyboard sections (no catalog
    dump: the device index, the kinds by family, the narration, the moments, the other visuals, the photos), cached in
    threed/treatment.json. {} when it fails: the storyboard goes on without it"""
    root = job / "threed"
    f = root / "treatment.json"
    key = hashlib.sha1(json.dumps(["film1", title, moments, cfg["model"], notes or "", sorted(photos or []), bool(foot),
                                  context or ""], sort_keys=True).encode()).hexdigest()[:12]
    if f.exists() and not force:
        try:
            got = json.loads(f.read_text(encoding="utf-8"))
            if got.get("key") == key:
                _say(engine, f"treatment — cached ({len((got.get('treatment') or {}).get('beats') or [])} beats)")
                return got.get("treatment") or {}
        except (OSError, ValueError):
            pass
    lang = ((engine.STYLE_INFO.get(style) or {}).get("language") or "English")
    language_line = f"Write every text that appears on screen in {lang}."
    _say(engine, f"treatment — Claude plans the film first (concept, motifs, set pieces, the beat plan; {cfg['model']})...")
    t0 = time.time()
    tr = SB.treatment(_ask(engine, cfg["model"]), title, [(a, b, t) for a, b, t in sents], moments, catalog, language_line,
                      context=context, notes=notes, photos=photos_block(photos) if photos else None, footage=bool(foot),
                      log=lambda s: engine.log(s.strip()))
    root.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"key": key, "treatment": tr}, indent=1, ensure_ascii=False), encoding="utf-8")
    if tr:
        sets = []
        for b in tr.get("beats") or []:
            if b.get("set") and b.get("set") not in sets:
                sets.append(b.get("set"))
        engine.log(f"  3D treatment ({time.time() - t0:.0f} s): {str(tr.get('concept', ''))[:140]} | "
                   f"{len(tr.get('beats') or [])} beats, {len(sets)} worlds ({', '.join(str(x) for x in sets[:10])}), "
                   f"{len(tr.get('motifs') or [])} motifs, {len(tr.get('wows') or [])} wows")
    else:
        _say(engine, "treatment — no usable plan this time; the storyboard goes on without it")
    return tr


def direct(engine, job: Path, style: str, title: str, moments: list, sents: list, context: str, cfg: dict,
           catalog: dict, force: bool, notes: str = "", photos: dict = None) -> dict:
    """the storyboard: one Opus call per section, side by side (at most three at once); `notes`: the script writer's
    notes for the whole film (beats.md header), in every call; `photos`: v3 photo_pool's real photos (none: today)"""
    root = job / "threed"
    f = root / "board_director.json"
    look = SB.look_id(cfg.get("preset")) if hasattr(SB, "look_id") else ""   # a look preset re-directs (staging + [LOOK])
    import inspect
    # v3 (WP7): the director may leave real-footage slots (fern's bursts on named people / events) when this video has
    # real archival film (archive_share > 0) and its storyboard.py knows them; off = today's call and cache key
    foot = bool(float(cfg.get("archive_share") or 0.0) > 0 and "footage" in inspect.signature(SB.storyboard).parameters)
    if foot and _spare_clips(engine, job, cfg) == 0:
        foot = False                              # NOCTURNE e2e: a slot nothing can fill is a 3-s frozen 3D frame
        _say(engine, "director — every real clip already has its own sentence: no footage slots, the 3D covers the moments")
    # FILM (4 Oct 2026): a NOCTURNE film gets a creative TREATMENT first (one small call: concept, motifs, set pieces, the
    # beat plan, colour script, archival / dossier / void windows, wows) that every section call follows; other looks:
    # no call, today's key
    film = bool(look) and hasattr(SB, "film_look") and SB.film_look(look) \
        and "treatment" in inspect.signature(SB.storyboard).parameters
    tr = _treatment(engine, job, title, moments, sents, context, cfg, catalog, force, notes, photos, foot, style) \
        if film else {}
    key = hashlib.sha1(json.dumps(["v3musts", moments, cfg["model"], cfg["section_s"]] + (["d2", notes] if notes else [])
                                  + (["look", look] if look else []) + (["photos", sorted(photos)] if photos else [])
                                  + (["footage"] if foot else [])
                                  + (["film", hashlib.sha1(json.dumps(tr, sort_keys=True).encode()).hexdigest()[:12]]
                                     if film else []),
                                  sort_keys=True).encode()).hexdigest()[:12]
    if film and tr:
        pkw_film = {"treatment": tr}
    else:
        pkw_film = {}
    pkw = {"footage": True} if foot else {}       # v3: the PHOTOS block, through storyboard(photos=) or appended
    if photos:
        block = photos_block(photos)
        pkw.update({"photos": block} if "photos" in inspect.signature(SB.storyboard).parameters
                   else {"extra": "\n\n" + block})
    if f.exists() and not force:
        try:
            got = json.loads(f.read_text(encoding="utf-8"))
            if got.get("key") == key:
                _say(engine, f"director — cached storyboard ({len(_all_scenes(got['board']))} scenes)")
                return got["board"]
        except (OSError, ValueError, KeyError):
            pass
    lang = ((engine.STYLE_INFO.get(style) or {}).get("language") or "English")
    language_line = (f"Write every text that appears on screen in {lang}." if lang.lower() != "english"
                     else "Write every text that appears on screen in English.")
    secs = sections(moments, cfg)
    ask = _ask(engine, cfg["model"])
    lines = [(a, b, t) for a, b, t in sents]

    def one(k):
        part = secs[k]
        _say(engine, f"director — section {k + 1}/{len(secs)}, {len(part)} moments, "
                     f"{sum(m['t1'] - m['t0'] for m in part):.0f} s (Claude {cfg['model']})...")
        sec_name = (f"section {k + 1} of {len(secs)} of the video" if len(secs) > 1 else "the whole video")
        try:
            return SB.storyboard(ask, title, lines, part, catalog, language_line,
                                 log=lambda s: engine.log(s.strip()), context=context, section=sec_name, notes=notes,
                                 **({"look": look} if look else {}), **pkw, **pkw_film)
        except (Exception, SystemExit) as e:                       # noqa: BLE001 - one bad section never skips the 3D
            _say(engine, f"director — section {k + 1} failed ({type(e).__name__}: {str(e)[:100]}); its moments "
                         f"go without 3D this time")
            return {"throughline": "", "cast": [], "money_shots": [], "moments": []}

    with ThreadPoolExecutor(max_workers=min(3, len(secs))) as ex:
        boards = list(ex.map(one, range(len(secs))))
    board = {"throughline": " / ".join(b.get("throughline", "") for b in boards if b.get("throughline")),
             "money_shots": [x for b in boards for x in b.get("money_shots") or []], "cast": [], "moments": []}
    cs = [x for b in boards for x in b.get("colour_script") or []]
    if cs:                                        # v3: the director's colour script (a note for the review)
        board["colour_script"] = cs
    if film:                                      # FILM: the board is checked as a NOCTURNE film (storyboard.FILM_LOOKS)
        board["look"] = look
        if tr:
            board["treatment"] = tr
        reels = [k for k, v in (photos or {}).items() if isinstance(v, dict) and v.get("film")]
        if reels:                                 # FILM 2: the FILMS newsreels the board checks count (R9 / D41)
            board["newsreels"] = reels
    fsp = [x for b in boards for x in b.get("footage") or [] if isinstance(x, dict)]
    if fsp:                                       # v3: the director's real-footage slots (gaps: footage fills them)
        board["footage"] = sorted(fsp, key=lambda x: float(x.get("t0") or 0))
        _say(engine, f"director — {len(fsp)} real-footage slot(s), {sum(float(x['t1']) - float(x['t0']) for x in fsp):.0f} s, "
                     f"left to the archival film")
    seen = set()
    for b in boards:
        for c in b.get("cast") or []:
            if isinstance(c, dict) and c.get("id") and c["id"] not in seen:
                seen.add(c["id"])
                board["cast"].append(c)
        board["moments"] += b["moments"]
    board["moments"].sort(key=lambda m: m["t0"])
    if not board["moments"]:
        raise RuntimeError("every section of the storyboard failed")
    root.mkdir(parents=True, exist_ok=True)
    chk = SB.board_checks(board, catalog=catalog)
    st = chk["stats"]
    f.write_text(json.dumps({"key": key, "board": board, "stats": st}, indent=1, ensure_ascii=False), encoding="utf-8")
    _say(engine, f"director — {len(_all_scenes(board))} scenes in {len(board['moments'])} moments"
                 + (f", cast: {', '.join(c['id'] for c in board['cast'])}" if board["cast"] else ""))
    engine.log(f"  3D director: shots {st['shots']}, average {st['avg']:.1f} s, longest {st['max']:.1f} s, "
               f"{len(board['money_shots'])} money shots, {st['violations']} grammar violation(s) for the review")
    _log_musts(engine, chk, "director")
    return board


def _log_musts(engine, chk: dict, when: str, board: dict = None) -> None:
    """one line: how many named things the words have, how many are on screen, which fail and why (the specs'
    verdict; + the review's eyes when the board carries its verdicts)"""
    mv = chk.get("musts") or {}
    if not mv:
        return
    eyes = [f"{m['id']}:{x.get('id')}" for m in (board or {}).get("moments") or [] for x in m.get("musts") or []
            if isinstance(x, dict) and (x.get("review") or {}).get("ok") is False]
    bad = [v for v in mv.values() if v.get("ok") is False]
    eye = sum(1 for v in mv.values() if v.get("ok") is None)
    engine.log(f"  3D musts ({when}): {len(mv)} named things, {len(mv) - len(bad) - eye} shown at their words, "
               f"{eye} no kind names (the review judges them), {len(bad)} failing"
               + ("" if not bad else " — " + " | ".join(f"{v['key']} '{str(v.get('text'))[:24]}' {','.join(v.get('codes') or [])}"
                                                      for v in bad[:8]))
               + (f"; the review's eyes fail {len(eyes)}: {', '.join(eyes[:8])}" if eyes else ""))


def review(engine, job: Path, style: str, title: str, board: dict, sents: list, context: str, cfg: dict,
           catalog: dict, force: bool) -> dict:
    """v2: previews of every open moment (5 frames per shot) -> contact sheets (one row per shot, <= 6 shots a sheet)
    -> one Opus review call per section: it scores every shot with QUALITY.md (story, subject, motion, craft, life),
    sees the engine's QA, the grammar checks and the words under each shot, and returns full specs only for the shots
    it rewrites (every shot under `pass_score` or with a hard fail) or whole moments it restructures. A moment the
    reviewer leaves untouched is done; the others go round again, up to `review_rounds` rounds."""
    rounds = cfg["review_rounds"]
    root = job / "threed" / "review"
    f = job / "threed" / "board_reviewed.json"
    lk = SB.look_id(cfg.get("preset")) if hasattr(SB, "look_id") else ""     # a look preset re-reviews (documentary: today's key)
    key = hashlib.sha1(json.dumps(["v3musts", board, rounds, cfg["preview_frac"]] + (["look", lk] if lk else []),
                                  sort_keys=True).encode()).hexdigest()[:12]
    if f.exists() and not force:
        try:
            got = json.loads(f.read_text(encoding="utf-8"))
            if got.get("key") == key:
                _say(engine, f"review — cached ({got.get('rounds', 0)} round(s))")
                return got["board"]
        except (OSError, ValueError, KeyError):
            pass
    if rounds <= 0:
        return board
    lang = ((engine.STYLE_INFO.get(style) or {}).get("language") or "English")
    language_line = f"Write every text that appears on screen in {lang}."
    fracs = [x for x in str(cfg["preview_frac"]).split(",") if x.strip()]
    nfr = len(fracs)
    open_moments = {m["id"] for m in board["moments"]}
    scores_all, history, story_all = {}, [], {}
    before_fix = rep_last = None
    done_rounds = 0
    # lean review: round 1 looks at every shot; later rounds only at the shots that did not pass (or were changed),
    # the last round only at hard fails — a shot that passed is approved and never paid for again
    lean = bool(cfg.get("lean_review", True))
    open_scenes = None
    whole_m = set()                    # moments a must needs restructured (a missing shot): reviewed whole, even when lean
    for rn in range(1, rounds + 1):
        todo = [m for m in board["moments"] if m["id"] in open_moments]
        if lean and open_scenes is not None:
            todo = [m if m["id"] in whole_m else dict(m, scenes=[s for s in m["scenes"] if s["id"] in open_scenes])
                    for m in todo]
            todo = [m for m in todo if m["scenes"]]
        if not todo:
            break
        sub = {"throughline": board.get("throughline", ""), "cast": board.get("cast", []), "moments": todo}
        scenes = _all_scenes(sub)
        rdir = root / f"r{rn}"
        if rdir.exists():
            shutil.rmtree(rdir, ignore_errors=True)
        # a later round only verifies fixes: start, middle and end of each shot are enough
        fr_now = fracs if (rn == 1 or not lean or len(fracs) <= 3) else [fracs[0], fracs[len(fracs) // 2], fracs[-1]]
        nfr = len(fr_now)
        _say(engine, f"previews — round {rn}/{rounds}, {len(scenes)} scenes, {nfr * len(scenes)} stills")
        rep = None
        for attempt in (1, 2):
            try:
                rep = _render(engine, _video(sub, preset=cfg.get("preset")), rdir,
                              ["--preview-frac", ",".join(fr_now), "--w", str(cfg["preview_w"]), "--h", str(cfg["preview_h"]),
                               "--quality", "draft"], f"previews round {rn}")
                break
            except Exception as e:                                 # noqa: BLE001 - no previews: render as planned
                # FILM 2 (5 Oct 2026): a film board tries a crashed preview round once more (the renderer died with
                # exit 5 on the pod in round 2 of FILM 1 and FILM 2 run 1: the film shipped after ONE review round)
                if attempt == 1 and board.get("look") in getattr(SB, "FILM_LOOKS", ()) and "renderer stopped" in str(e):
                    _say(engine, f"previews round {rn} crashed ({str(e)[:90]}) — once more")
                    continue
                _say(engine, f"previews failed — {str(e)[:200]}; the storyboard goes to the final render as it is")
                rep = None
                break
        if rep is None:
            break
        issues = _issues(rep)
        chk = SB.board_checks(board, catalog=catalog)
        spec_shots, spec_moments = SB.spec_hard(chk)          # the must hard fails (29 Sep): repaired like the engine's
        shows = _shows_text(board, chk)
        words = _scene_words(board, sents)
        if lean and open_scenes is not None:
            # fewer shots are left: pack them into fewer calls (each call carries the ~17k-token prompt again)
            per = max(6, int(cfg.get("lean_call_scenes", 24)))
            secs, cur, n = [], [], 0
            for m in todo:
                if cur and n + len(m["scenes"]) > per:
                    secs.append(cur)
                    cur, n = [], 0
                cur.append(m)
                n += len(m["scenes"])
            if cur:
                secs.append(cur)
        else:
            secs = sections(todo, cfg)
        n_sheets = sum((len(_all_scenes({"moments": s})) + cfg["sheet_scenes"] - 1) // cfg["sheet_scenes"] for s in secs)
        _say(engine, f"review {rn}/{rounds} — Claude is looking at {nfr * len(scenes)} stills of {len(scenes)} scenes"
                     f" in {n_sheets} sheet(s)...")

        def one(k):
            part = {"throughline": board.get("throughline", ""), "money_shots": board.get("money_shots", []),
                    "cast": board.get("cast", []), "moments": secs[k]}
            sc = _all_scenes(part)
            info = {s["id"]: dict(chk["metrics"].get(s["id"], {}), words=words.get(s["id"], ""), shows=shows.get(s["id"], ""))
                    for s in sc}
            paths, legend = contact_sheets(rep, sc, rdir / f"sheet_{k + 1}", info, per_sheet=int(cfg["sheet_scenes"]),
                                           frames=nfr)
            prompt = SB.review_prompt(title, part, legend, words, {s["id"]: issues.get(s["id"], []) for s in sc},
                                      rn, rounds, language_line, context, checks=chk, full_board=board, catalog=catalog,
                                      **({"look": cfg["preset"]} if SB.look_id(cfg.get("preset")) else {}))
            raw = _look(engine, prompt, paths, cfg["model"], SB.REVIEW_TOKENS)
            try:
                reply = SB._json_object(raw)
            except (ValueError, json.JSONDecodeError):
                with _LOCK:
                    USAGE["repairs"] += 1
                raw = _look(engine, prompt + "\n\nYour previous reply was not valid JSON. Output ONLY the JSON object.",
                            paths, cfg["model"], SB.REVIEW_TOKENS)
                reply = SB._json_object(raw)
            return k, reply

        with ThreadPoolExecutor(max_workers=min(3, len(secs))) as ex:
            results = list(ex.map(lambda k: _safe(engine, one, k), range(len(secs))))
        before_fix, rep_last = copy.deepcopy(board), rep
        changed_total, next_open = 0, set()
        for k, reply in results:
            ids = {m["id"] for m in secs[k]}
            if not isinstance(reply, dict):
                next_open |= ids                                   # the call failed: look again next round
                continue
            part = {"throughline": board.get("throughline", ""), "money_shots": board.get("money_shots", []),
                    "cast": board.get("cast", []), "moments": secs[k]}
            flagged = {sid for sid, lines in issues.items() if _hard(lines)}      # the engine's own verdict per shot
            flagged |= spec_shots                                                   # + the must hard fails
            if lean and open_scenes is not None:
                # only part of each moment is on the sheets now: shots may be repaired, the moment is not restructured
                # — unless a must needs a new shot there (whole_m: the moment is on the sheets whole)
                reply = dict(reply)
                reply["moments"] = [x for x in reply.get("moments") or [] if isinstance(x, dict)
                                    and str(x.get("id")) in {str(i) for i in whole_m}]
            new, changed, verdict, scores, touched = SB.apply_review(part, reply, catalog,
                                                                     log=lambda s: engine.log(s.strip()), flagged=flagged,
                                                                     last_round=(rn == rounds and rounds > 1),
                                                                     restructure_ok=spec_moments)
            by = {m["id"]: m for m in new["moments"]}
            if lean and open_scenes is not None:
                def _merge(old):
                    if old["id"] in whole_m and old["id"] in by:
                        return by[old["id"]]                          # reviewed whole: may have been restructured
                    got = {s["id"]: s for s in (by.get(old["id"]) or {}).get("scenes", [])}
                    return dict(old, scenes=[got.get(s["id"], s) for s in old["scenes"]],
                                musts=(by.get(old["id"]) or {}).get("musts", old.get("musts") or []))
                board["moments"] = [_merge(m) if m["id"] in ids else m for m in board["moments"]]
            else:
                board["moments"] = [by.get(m["id"], m) if m["id"] in ids else m for m in board["moments"]]
            board["cast"] = new.get("cast", board.get("cast", []))
            if isinstance(reply.get("money_shots"), list) and reply["money_shots"]:
                keep = [x for x in board.get("money_shots") or []
                        if str(x.get("scene")) not in {s["id"] for m in secs[k] for s in m["scenes"]}]
                board["money_shots"] = keep + new.get("money_shots", [])
            scores_all.update(scores)
            changed_total += changed
            next_open |= touched
            (rdir / f"review_{k + 1}.json").write_text(json.dumps(reply, indent=1, ensure_ascii=False), encoding="utf-8")
            notes = [str(n) for n in (reply.get("notes") or [])][:5]
            if notes:
                engine.log("  3D review: " + " | ".join(n[:110] for n in notes))
            story = [x for x in reply.get("story") or [] if isinstance(x, dict)]
            if story:
                story_all.update({str(x.get("moment")): x for x in story})
                engine.log("  3D review: story " + " | ".join(
                    f"moment {x.get('moment')}: {x.get('score')}/2" + (f" (missing {str(x.get('missing'))[:60]})"
                                                                      if x.get("missing") and str(x.get("missing")).lower()
                                                                      not in ("none", "nothing", "-") else "")
                    for x in story[:6]))
        got = [scores_all[s["id"]] for s in scenes if s["id"] in scores_all]
        avg = sum(x["total"] for x in got) / max(1, len(got))
        low = [s["id"] for s in scenes if s["id"] in scores_all and
               (scores_all[s["id"]]["total"] < cfg["pass_score"] or scores_all[s["id"]]["hard"])]
        hard = sum(1 for x in got if x["hard"])
        history.append({"round": rn, "scenes": len(scenes), "scored": len(got), "avg": round(avg, 2), "below": low,
                        "hard": hard, "changed": changed_total, "violations": chk["stats"]["violations"],
                        "scores": {s["id"]: scores_all.get(s["id"], {}).get("total") for s in scenes}})
        chk_after = SB.board_checks(board, catalog=catalog)
        spec_after, whole_after = SB.spec_hard(chk_after)
        _log_musts(engine, chk_after, f"after review {rn}", board)
        if lean:
            # next round: the shots that failed (or were changed and need a look); the last round: hard fails only
            last_next = (rn + 1 == rounds)
            eng_hard = {sid for sid, lines in issues.items() if _hard(lines)} | spec_after
            was = {s["id"]: s for m in before_fix["moments"] for s in m["scenes"]}
            now = {s["id"]: s for m in board["moments"] for s in m["scenes"]}
            nxt = set()
            for s in scenes:
                sid = s["id"]
                sc = scores_all.get(sid)
                is_hard = bool(sc and sc.get("hard")) or sid in eng_hard
                is_low = sc is None or sc.get("total", 0) < cfg["pass_score"]
                changed_now = sid in now and json.dumps(now[sid], sort_keys=True) != json.dumps(was.get(sid), sort_keys=True)
                if is_hard or (not last_next and (is_low or changed_now)):
                    nxt.add(sid)
            nxt |= {sid for sid in now if sid not in was}                  # a shot the review added is new: look at it
            nxt |= {sid for sid in spec_after if sid in now}               # a must still failing: look again
            open_scenes = nxt
            whole_m = set(whole_after)
            open_moments = {m["id"] for m in board["moments"] if any(x["id"] in nxt for x in m["scenes"])}
        else:
            open_moments = next_open
        done_rounds = rn
        with _LOCK:
            USAGE["rounds"] += 1
        if got:
            engine.log(f"  3D review: scores {avg:.1f}/10 average over {len(got)} shots, {len(low)} under "
                       f"{cfg['pass_score']:.0f} or hard-failed ({hard} hard fail(s)), {chk['stats']['violations']} "
                       f"grammar violation(s) before the fixes")
        _say(engine, f"review {rn}/{rounds} — {changed_total} of {len(scenes)} scenes fixed"
                     + ("" if open_moments else "; the director signs off"))
    if cfg.get("verify_last") and open_moments and done_rounds == rounds and before_fix is not None:
        board = verify_last(engine, root, board, before_fix, open_moments, rep_last, cfg)
    chk = SB.board_checks(board, catalog=catalog)
    left = SB.checks_text(chk)
    if left:
        engine.log(f"  3D review: {chk['stats']['violations']} grammar violation(s) left after the review: "
                   + " | ".join(left.splitlines()[:6]))
    _log_musts(engine, chk, "final board", board)
    try:
        mt = SB.musts_table(board, chk)
    except Exception:                                              # noqa: BLE001
        mt = []
    f.write_text(json.dumps({"key": key, "board": board, "rounds": done_rounds, "scores": scores_all,
                             "story": story_all, "history": history, "stats": chk["stats"], "musts": mt}, indent=1,
                            ensure_ascii=False), encoding="utf-8")
    return board


HARD_CODES = ("interior_water", "clipping", "heading_snap", "face_blown", "blown_area", "label_clipped", "no_subject")
OFFSCREEN_HARD = 60        # subject_offscreen: the target off-screen in >= this % of the shot is a hard fail (D2)


def _hard(lines: list) -> set:
    """the engine findings that make a shot worse than useless: it failed to build, its camera failed QA or was
    replaced, the safety pass lifted it by metres, or a physical-correctness code (E1)"""
    out = set()
    for x in lines or []:
        if x.startswith(("FAILED TO BUILD", "camera QA FAILED", "the camera move was replaced")):
            out.add(x.split(":")[0])
        for c in HARD_CODES:
            if re.search(rf"\b{c}:", x):
                out.add(c)
        for m in re.finditer(r"lifted (\d+(?:\.\d+)?) m", x):
            if float(m.group(1)) > 3.0:
                out.add("lifted")
        m = re.search(r"\bsubject_offscreen:.*? in (\d+) % of the shot", x)
        if m and int(m.group(1)) >= OFFSCREEN_HARD:
            out.add("subject_offscreen")
    return out


def verify_last(engine, root: Path, board: dict, before: dict, changed: set, rep_before: dict, cfg: dict) -> dict:
    """the last review round's fixes are never looked at again: preview the moments it changed once more (GPU only, no
    Claude call) and keep a fix only when the engine finds nothing worse in it than in the version it replaced"""
    todo = [m for m in board["moments"] if m["id"] in changed]
    if not todo:
        return board
    vdir = root / "verify"
    if vdir.exists():
        shutil.rmtree(vdir, ignore_errors=True)
    sub = {"cast": board.get("cast", []), "moments": todo}
    _say(engine, f"checking the last fixes — {len(_all_scenes(sub))} scenes, previews only (no Claude call)")
    try:
        rep = _render(engine, _video(sub, preset=cfg.get("preset")), vdir, ["--preview-frac", "0.5", "--w", str(cfg["preview_w"]), "--h",
                                                  str(cfg["preview_h"]), "--quality", "draft"], "checking the last fixes")
    except Exception as e:                                         # noqa: BLE001 - keep the fixes as they are
        _say(engine, f"checking the last fixes failed — {str(e)[:160]}; the fixes go to the final render unchecked")
        return board
    now, then = _issues(rep), _issues(rep_before or {})
    old_m = {m["id"]: m for m in before["moments"]}
    reverted = []
    for i, m in enumerate(board["moments"]):
        if m["id"] not in changed or m["id"] not in old_m:
            continue
        old_s = {s["id"]: s for s in old_m[m["id"]]["scenes"]}
        same_shape = [s["id"] for s in m["scenes"]] == list(old_s)
        worse = {s["id"]: _hard(now.get(s["id"], [])) - _hard(then.get(s["id"], [])) for s in m["scenes"]}
        worse = {k: v for k, v in worse.items() if v}
        if not worse:
            continue
        if same_shape:
            m["scenes"] = [old_s[s["id"]] if s["id"] in worse else s for s in m["scenes"]]
            reverted += [f"{k} ({', '.join(sorted(v))})" for k, v in worse.items()]
        else:                                                      # a restructured moment goes back whole
            board["moments"][i] = old_m[m["id"]]
            reverted.append(f"moment {m['id']} ({', '.join(sorted(set().union(*worse.values())))})")
    engine.log("  3D review: the last fixes checked" + (f"; kept the earlier version of {', '.join(reverted)}"
                                                        if reverted else "; all kept"))
    return board


def _safe(engine, fn, k):
    try:
        return fn(k)
    except (Exception, SystemExit) as e:                           # noqa: BLE001 - one section keeps its specs
        _say(engine, f"review of section {k + 1} skipped — {str(e)[:160]}")
        return k, None


def final_render(engine, job: Path, board: dict, cfg: dict, force: bool) -> dict:
    """every scene at 1920x1080; -> {scene id: mp4}. A scene whose camera still fails QA is rendered with --force
    once; a scene that cannot be built at all is left out (its moment goes to footage)."""
    out = job / "threed" / "final"
    scenes = _all_scenes(board)
    stamp = out / "stamp.json"
    key = hashlib.sha1(json.dumps([_video(board, cfg["sub"], preset=cfg.get("preset"))], sort_keys=True).encode()).hexdigest()[:12]
    have = {}
    if stamp.exists() and not force:
        try:
            st = json.loads(stamp.read_text(encoding="utf-8"))
            if st.get("key") == key:
                have = {sid: p for sid, p in (st.get("mp4") or {}).items() if Path(p).exists()}
        except (OSError, ValueError):
            have = {}
    todo = [s for s in scenes if s["id"] not in have]
    if not todo:
        _say(engine, f"final render — cached ({len(have)} scenes)")
        return have
    if out.exists() and not have:
        shutil.rmtree(out, ignore_errors=True)
    n = len(scenes)
    base = len(have)
    _say(engine, f"final render {base}/{n} scenes — 1920x1080, {cfg['sub']} sub-frames, on this computer's GPU")

    def prog(k):
        _say(engine, f"final render {base + k}/{n} scenes")
    sub = {"cast": board.get("cast", []), "moments": [{"id": 0, "scenes": todo}]}
    rep = _render(engine, _video(sub, cfg["sub"], preset=cfg.get("preset")), out, ["--quality", "final"], "final render", n, prog)
    got = dict(have)
    retry = []
    for s in rep.get("scenes") or []:
        if s.get("mp4") and Path(s["mp4"]).exists():
            got[str(s["id"])] = s["mp4"]
        elif s.get("status") == "failed_qa":
            retry.append(str(s["id"]))
    if retry:
        _say(engine, f"final render — {len(retry)} scene(s) failed the camera check, rendering them as designed")
        sub2 = {"cast": board.get("cast", []), "moments": [{"id": 0, "scenes": [s for s in todo if s["id"] in retry]}]}
        try:
            rep2 = _render(engine, _video(sub2, cfg["sub"], preset=cfg.get("preset")), out, ["--quality", "final", "--force"], "final render (forced)",
                           n, lambda k: prog(len(got) - base + k))
            for s in rep2.get("scenes") or []:
                if s.get("mp4") and Path(s["mp4"]).exists():
                    got[str(s["id"])] = s["mp4"]
        except Exception as e:                                     # noqa: BLE001
            _say(engine, f"final render (forced) failed — {str(e)[:160]}")
    stamp.write_text(json.dumps({"key": key, "mp4": got}, indent=1), encoding="utf-8")
    _say(engine, f"final render done — {len(got)} of {n} scenes in {rep.get('_s', 0) / 60:.1f} min")
    return got


# ── the final repair pass: nothing black ships ────────────────────────────────────────────────────────────────────────
# Every final clip is measured (luma p90 / mean / std at 20, 50 and 80 % of the shot). A shot that is black, near-black
# or empty (its hero off the frame, a speck, lost in the dark) is re-framed by Claude from a strip of its REAL final
# frames, checked on a 2-frame preview (one retry), else given a deterministic hero framing, and final-rendered again.
REPAIR_P90, REPAIR_STD, REPAIR_BATCH = 45.0, 5.0, 8
REPAIR_FRACS = "0.2,0.5,0.8"          # the previews look where the final measurement looks (a black start is caught)
SPACE_SKIP = ("space.starfield", "space.asteroid_field", "space.rocket_exhaust")


def _luma(path) -> dict:
    """p90 / mean / std of a frame (a still file, or an (mp4, t) pair), luma 0..255 on a 160x90 thumb"""
    import numpy as np
    try:
        if isinstance(path, tuple):
            mp4, t = path
            r = subprocess.run([os.environ.get("FFMPEG") or "ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i",
                                str(mp4), "-frames:v", "1", "-vf", "scale=160:90,format=gray", "-f", "rawvideo", "-"],
                               capture_output=True, timeout=60)
            a = np.frombuffer(r.stdout, dtype=np.uint8)
            if a.size < 160 * 90:
                return {}
            a = a[:160 * 90].astype(float)
        else:
            from PIL import Image
            a = np.asarray(Image.open(path).convert("L").resize((160, 90)), dtype=float).ravel()
        return {"p90": round(float(np.percentile(a, 90)), 1), "mean": round(float(a.mean()), 1),
                "std": round(float(a.std()), 1), "lit": round(float((a > 40).mean()), 4)}
    except Exception:                                              # noqa: BLE001 - unmeasurable = not judged
        return {}


REPAIR_LIT = 0.04          # a frame reads when >= 4 % of it is lit (luma > 40): a planet on black space passes, a speck not


def _preset_qa(cfg: dict, catalog: dict = None) -> dict:
    """the look preset's check thresholds (engine core/presets.js, exported to catalog.json "presets"); {} = today's"""
    p = SB.look_id((cfg or {}).get("preset")) if hasattr(SB, "look_id") else ""
    if not p:
        return {}
    cat = catalog if isinstance(catalog, dict) else {}
    if not cat.get("presets"):
        try:
            cat = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cat = {}
    return dict(((cat.get("presets") or {}).get(p) or {}).get("qa") or {})


def _verdict(stats: list, th: dict = None) -> list:
    """the reasons a shot is black / dark / empty, [] when it reads: ANY measured frame black — under 4 % of it lit
    (a speck, an empty void; a shot that starts from a dot or ends in the dark flashes black too) — every frame dim
    (p90 < 50 and under 10 % lit), or ANY frame empty (std < 5.5). A hero on black space is NOT black: the lit area
    counts, not the p90 of a frame that is mostly sky. th: a look preset's own repair_p90 / repair_lit / repair_std
    (noir and the hologram are dark by design); None = today's constants."""
    th = th or {}
    REPAIR_P90, REPAIR_LIT, REPAIR_STD = (th.get("repair_p90", globals()["REPAIR_P90"]), th.get("repair_lit", globals()["REPAIR_LIT"]),
                                          th.get("repair_std", globals()["REPAIR_STD"]))
    got = [x for x in stats if x]
    if not got:
        return ["no frames"]
    why = []
    lit = "/".join(f"{100 * x.get('lit', 0):.0f}%" for x in got)
    if any(x.get("lit", 1.0 if x["p90"] >= REPAIR_P90 else 0.0) < REPAIR_LIT for x in got):
        why.append(f"black (lit {lit})")
    elif all(x["p90"] < REPAIR_P90 + 5 and x.get("lit", 0) < 0.06 for x in got):
        why.append(f"dark (lit {lit}, p90 " + "/".join(f"{x['p90']:.0f}" for x in got) + ")")
    if any(x["std"] < REPAIR_STD + 0.5 for x in got):
        why.append("empty (std " + "/".join(f"{x['std']:.1f}" for x in got) + ")")
    return why


def _cached(cdir: Path, ids: list, specs: dict) -> dict:
    """the candidates an interrupted repair already paid for (cand.json, else the render specs in video.json with the
    board's own length back and any key the dissolve extension added dropped)"""
    got = {}
    try:
        if (cdir / "cand.json").exists():
            got = json.loads((cdir / "cand.json").read_text(encoding="utf-8"))
        elif (cdir / "video.json").exists():
            for sc in json.loads((cdir / "video.json").read_text(encoding="utf-8")).get("scenes") or []:
                sid = str(sc.get("id"))
                if sid in specs:
                    sc["dur"] = specs[sid]["dur"]
                    cam = sc.get("camera") or {}
                    if isinstance(cam.get("keys"), list):
                        cam["keys"] = [k for k in cam["keys"] if not (isinstance(k, dict) and isinstance(k.get("t"), (int, float))
                                                                      and k["t"] > float(sc["dur"]) + 0.01)] or cam["keys"]
                    sc.pop("render", None)
                    got[sid] = sc
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in got.items() if k in ids}


def _cached_report(cdir: Path, ids, preset=None) -> dict:
    """a preview report an interrupted repair left — only if the engine has not changed since (catalog.json is
    rewritten by every engine sync) and its stills carry the video's look preset (the engine reports load.look.preset;
    documentary = none)"""
    try:
        f = cdir / "report.json"
        if f.stat().st_mtime < (ROOT / "catalog.json").stat().st_mtime:
            return {}
        rep = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    want = (SB.look_id(preset) if hasattr(SB, "look_id") else "") or None
    have = {str(x.get("id")) for x in rep.get("scenes") or [] if x.get("stills")
            and (((x.get("load") or {}).get("look") or {}).get("preset") or None) == want}
    return rep if set(ids) <= have else {}


def measure_clip(engine, mp4: str, th: dict = None) -> tuple:
    d = engine._video_dur(Path(mp4)) if Path(mp4).exists() else 0.0
    if d <= 0:
        return [], ["missing clip"]
    stats = [_luma((mp4, d * f)) for f in (0.2, 0.5, 0.8)]
    return stats, _verdict(stats, th)


def _frames(mp4: str, d: float, out: Path, sid: str) -> list:
    """three 640x360 frames of a final clip (20 / 50 / 80 %) for the repair sheet"""
    got = []
    for f in (0.2, 0.5, 0.8):
        pth = out / f"{sid}_{f:.1f}.jpg"
        subprocess.run([os.environ.get("FFMPEG") or "ffmpeg", "-v", "error", "-y", "-ss", f"{d * f:.3f}", "-i", str(mp4),
                        "-frames:v", "1", "-vf", "scale=640:360", str(pth)], capture_output=True, timeout=60)
        if pth.exists():
            got.append({"t": d * f, "file": str(pth)})
    return got


def _space_body(o: dict) -> bool:
    k = str(o.get("kind", ""))
    return k.startswith("space.") and k not in SPACE_SKIP + ("space.lineup", "space.solar_system", "space.astronaut")


def rescue_spec(s: dict) -> dict:
    """a safe hero framing for a shot that stayed black: planets -> orbit_planet at ~2.6 radii (3.4 with rings), the
    lineup -> in front of the row, the Solar System -> from above its outer orbit, figures / the astronaut -> a 3/4 medium
    at eye height, a prop -> macro, a cloud world -> the lit upper decks. The purpose, the words and the length stay."""
    import math
    r = json.loads(json.dumps(s))
    objs = r.get("objects") or []
    cam = r.setdefault("camera", {})
    look = r.setdefault("look", {})
    tg = str(cam.get("target") or "")
    idx = None
    m = re.match(r"objects:(\d+)", tg)
    if m and int(m.group(1)) < len(objs):
        idx = int(m.group(1))
    if idx is None or str(objs[idx].get("kind", "")) in SPACE_SKIP:
        idx = next((i for i, o in enumerate(objs) if _space_body(o) or str(o.get("kind")) in ("space.lineup", "space.solar_system", "space.astronaut")), idx)
    biome = str((r.get("world") or {}).get("biome", ""))
    dur = float(r.get("dur", 3.0))
    if idx is not None:
        o = objs[idx]
        k = str(o.get("kind", ""))
        at = o.get("at") if isinstance(o.get("at"), (list, tuple)) else [0, 0]
        ax, az = float(at[0]), float(at[-1])
        if _space_body(o):
            rings = k in ("space.saturn", "space.uranus") and o.get("rings", True) is not False
            r["camera"] = {"move": "orbit_planet", "target": f"objects:{idx}", "dist": 3.4 if rings else 2.6, "arc": 26,
                           "el": 12, "fov": 40}
            if float(o.get("phase", 0) or 0) > 110:
                o["phase"] = 45
            look["exposure"] = max(1.2, float(look.get("exposure", 1.0) or 1.0))
            return r
        if k == "space.lineup":
            E, gap = float(o.get("earth_radius", 40)), float(o.get("gap", 0.35))
            RR = {"mercury": 0.383, "venus": 0.949, "earth": 1, "mars": 0.532, "jupiter": 11.21, "saturn": 9.45,
                  "uranus": 4.01, "neptune": 3.88, "pluto": 0.186}
            order = [p_ for p_ in (o.get("planets") or list(RR)) if p_ in RR]
            x = 0.0
            for p_ in order:
                w = E * RR[p_] * (2.3 if p_ == "saturn" else 1)
                x += 2 * w + E * gap * 2
            half = x / 2
            D = max(half * 1.75, E * 30)
            y0 = float(o.get("y", 0) or 0)
            r["camera"] = {"move": "keys", "target": f"objects:{idx}", "fov": 40, "keys": [
                {"t": 0, "pos": [ax - half * 0.05, y0 + E * 6, az + D * 1.12], "look": [ax, y0 + E * 5, az], "fov": 40},
                {"t": dur, "pos": [ax + half * 0.05, y0 + E * 5.5, az + D], "look": [ax, y0 + E * 5, az], "fov": 38}]}
            look["exposure"] = max(1.2, float(look.get("exposure", 1.0) or 1.0))
            return r
        if k == "space.solar_system":
            R0 = float(o.get("size", 400))
            a0, a1 = math.radians(20), math.radians(32)
            r["camera"] = {"move": "keys", "target": f"objects:{idx}", "fov": 40, "keys": [
                {"t": 0, "pos": [ax + 1.6 * R0 * math.cos(a0), 0.9 * R0, az + 1.6 * R0 * math.sin(a0)], "look": [ax, 0, az], "fov": 40},
                {"t": dur, "pos": [ax + 1.5 * R0 * math.cos(a1), 0.85 * R0, az + 1.5 * R0 * math.sin(a1)], "look": [ax, 0, az], "fov": 40}]}
            look["exposure"] = max(1.2, float(look.get("exposure", 1.0) or 1.0))
            return r
        if k == "space.astronaut" or k.startswith("detail."):
            y = float(o.get("y", 0) or 0)
            h = math.radians(float(o.get("heading", 180) or 180) + 35)
            dist, hy = (4.2, y + 1.3) if k == "space.astronaut" else (0.8, y + 0.15)
            fx, fz = math.sin(h), -math.cos(h)
            r["camera"] = {"move": "keys", "target": f"objects:{idx}", "limits": "macro" if k.startswith("detail.") else "eye",
                           "keys": [{"t": 0, "at": [ax + fx * dist * 1.15, az + fz * dist * 1.15], "alt": hy + 0.1, "look": [ax, hy, az], "fov": 32},
                                    {"t": dur, "at": [ax + fx * dist, az + fz * dist], "alt": hy, "look": [ax, hy, az], "fov": 30}]}
            look["exposure"] = max(1.15, float(look.get("exposure", 1.0) or 1.0))
            return r
        r["camera"] = {"move": "push_in", "target": f"objects:{idx}", "fov": 34, "speed": "slow"}
        return r
    cast = [c for c in r.get("cast") or [] if isinstance(c, dict)]
    if cast:
        r["camera"] = {"move": "push_in", "target": f"ref:{cast[0].get('ref')}", "fov": 32, "speed": "slow"}
    elif r.get("groups"):
        r["camera"] = {"move": "push_in", "target": "groups:0", "fov": 34, "speed": "slow"}
    elif biome.endswith("_clouds"):
        r["camera"] = {"move": "fall_through", "from": 700, "to": -600, "pitch": -30, "pitch_end": -20, "spin": 20, "fov": 60}
    look["exposure"] = max(1.3, float(look.get("exposure", 1.0) or 1.0))
    return r


def _preview_ok(rep: dict, th: dict = None) -> dict:
    """{scene id: [] (it reads) | [reasons]} from a 2-frame preview render (th: the look preset's thresholds; by default
    the ones the engine reported for the scene, load.qa — none for documentary)"""
    out = {}
    for sc in rep.get("scenes") or []:
        sid = str(sc.get("id"))
        cam = (sc.get("load") or {}).get("camera") or {}
        why = []
        if sc.get("status") == "error":
            why.append("failed to build")
        if cam.get("move") == "flyover_high" and cam.get("requested") != "flyover_high":
            why.append("the camera fell back to a high flyover")
        stills = [_luma(st["file"]) for st in sc.get("stills") or [] if Path(st.get("file", "")).exists()]
        why += _verdict(stills, th or (sc.get("load") or {}).get("qa")) if stills else ["no stills"]
        out[sid] = why
    return out


def repair_pass(engine, job: Path, board: dict, mp4: dict, cfg: dict, catalog: dict, sents: list, title: str,
                style: str = "3d", only: set = None) -> tuple:
    """measure every final clip; Claude re-frames the black/empty ones from their real frames (batches of 8, a
    preview check, one retry), a deterministic hero framing rescues the rest; the fixed shots are final-rendered and
    replace their clips. `only`: measure just these shots (the redo's new clips). -> (board, mp4 map, summary)"""
    root = job / "threed" / ("repair" if only is None else "repair_redo")
    if only is not None:
        shutil.rmtree(root, ignore_errors=True)                     # a redo's check never reuses an older one's previews
    root.mkdir(parents=True, exist_ok=True)
    order = [s["id"] for s in _all_scenes(board) if only is None or s["id"] in only]
    specs = {s["id"]: s for s in _all_scenes(board)}
    meas = {}
    th = _preset_qa(cfg, catalog)                                   # a dark look preset is not "black" (noir, hologram)
    with ThreadPoolExecutor(max_workers=6) as ex:
        for sid, res in zip(order, ex.map(lambda k: measure_clip(engine, mp4.get(k, ""), th) if mp4.get(k) else ([], ["missing clip"]), order)):
            meas[sid] = res
    flagged = [sid for sid in order if meas[sid][1]]
    summary = {"measured": len(order), "flagged": len(flagged), "fixed": 0, "rescued": 0, "unfixed": [], "fixes": {}}
    (root / "measure.json").write_text(json.dumps({k: {"stats": v[0], "why": v[1]} for k, v in meas.items()}, indent=1),
                                       encoding="utf-8")
    _say(engine, f"repair — measured {len(order)} scenes: {len(flagged)} black or empty")
    if not flagged:
        return board, mp4, summary
    words = _scene_words(board, sents)
    lang = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("language") or "English"
    tpl = (ROOT / "director" / "repair.md").read_text(encoding="utf-8")
    kinds = SB._kinds(catalog)
    biomes = sorted({k.split(".", 1)[1] for k in kinds if k.startswith("biome.")}) or ["plains"]
    cast_ids = {c.get("id") for c in board.get("cast", []) if isinstance(c, dict)} | {"witness"}
    moves = SB.moves_of(catalog)
    fixed, notes_all = {}, []
    todo = list(flagged)
    frames = {}
    fdir = root / "frames"
    fdir.mkdir(exist_ok=True)
    for sid in todo:
        if mp4.get(sid) and Path(mp4[sid]).exists():
            frames[sid] = _frames(mp4[sid], engine._video_dur(Path(mp4[sid])), fdir, sid)
    last_why = {sid: meas[sid][1] for sid in todo}
    # 0. the engine may have been fixed since these clips were rendered (E4: the space "ground" 10 km down): preview the
    #    flagged shots UNCHANGED first; the ones that now read only need a final re-render
    p0 = root / "p0"
    rep0 = _cached_report(p0, todo, preset=cfg.get("preset"))
    if not rep0:
        shutil.rmtree(p0, ignore_errors=True)
        _say(engine, f"repair — previews of the {len(todo)} flagged shots as they are (the engine may have fixed them)")
        try:
            rep0 = _render(engine, _video({"cast": board.get("cast", []), "moments": [{"id": 0, "scenes": [specs[x] for x in todo]}]}, preset=cfg.get("preset")),
                           p0, ["--preview-frac", REPAIR_FRACS, "--w", str(cfg["preview_w"]), "--h", str(cfg["preview_h"]),
                                "--quality", "draft"], "repair previews 0")
        except Exception as e:                                     # noqa: BLE001
            _say(engine, f"repair previews failed — {str(e)[:160]}")
            rep0 = {}
    ok0 = _preview_ok(rep0) if rep0 else {}
    for sid in list(todo):
        if ok0.get(sid) == []:
            fixed[sid] = specs[sid]
            summary["fixes"][sid] = "re-rendered unchanged (the engine fix)"
    st0 = {str(sc.get("id")): sc.get("stills") or [] for sc in (rep0 or {}).get("scenes") or []}
    for sid in todo:
        if sid not in fixed and st0.get(sid):
            frames[sid] = st0[sid]                                  # Claude looks at the shot as the engine renders it NOW
            last_why[sid] = ok0.get(sid) or last_why[sid]
    todo = [sid for sid in todo if sid not in fixed]
    _say(engine, f"repair — {len(fixed)} of {len(flagged)} read unchanged on this engine; {len(todo)} to re-frame")
    for attempt in (1, 2):
        if not todo:
            break
        cdir = root / f"p{attempt}"
        cached = _cached(cdir, todo, specs)
        ask_ids = [sid for sid in todo if sid not in cached]
        batches = [ask_ids[i:i + REPAIR_BATCH] for i in range(0, len(ask_ids), REPAIR_BATCH)]
        _say(engine, f"repair {attempt}/2 — Claude re-frames {len(todo)} black or empty shots in {len(batches)} call(s)..."
                     + (f" ({len(cached)} fixes kept from the interrupted run)" if cached else ""))

        def one(k):
            ids = batches[k]
            fake = {"scenes": [{"id": sid, "stills": frames.get(sid) or []} for sid in ids]}
            sc = [specs[sid] for sid in ids]
            info = {sid: {"words": words.get(sid, "")} for sid in ids}
            paths, legend = contact_sheets(fake, sc, root / f"a{attempt}_sheet_{k + 1}", info, per_sheet=REPAIR_BATCH, frames=3)
            shows = _shows_text(board, {})
            shots = "\n\n".join(
                f"{sid} ({float(specs[sid]['dur']):.2f} s): \"{words.get(sid, '')}\""
                + (f"\n  must show (keep it in frame, it is what the words name): {shows[sid]}" if shows.get(sid) else "")
                + "\n  measured: "
                + "; ".join(f"p90 {x.get('p90')}, mean {x.get('mean')}, std {x.get('std')}" for x in (meas[sid][0] or []) if x)
                + f"\n  why: {', '.join(last_why.get(sid) or [])}\n  spec: {json.dumps(SB.render_spec(specs[sid]), ensure_ascii=False)}"
                for sid in ids)
            prompt = (tpl.replace("[LANGUAGE LINE]", f"Write every text that appears on screen in {lang}.")
                      .replace("[TITLE]", title).replace("[SHEET]", "\n".join(legend)).replace("[SHOTS]", shots)
                      .replace("[MOVES DOC]", SB.moves_doc(catalog)).replace("[CATALOG]", SB.catalog_text(catalog, look=cfg.get("preset"))))
            raw = _look(engine, prompt, paths, cfg["model"], SB.REVIEW_TOKENS)
            try:
                return k, SB._json_object(raw)
            except (ValueError, json.JSONDecodeError):
                with _LOCK:
                    USAGE["repairs"] += 1
                raw = _look(engine, prompt + "\n\nYour previous reply was not valid JSON. Output ONLY the JSON object.",
                            paths, cfg["model"], SB.REVIEW_TOKENS)
                return k, SB._json_object(raw)

        results = []
        if batches:
            with ThreadPoolExecutor(max_workers=min(4, len(batches))) as ex:
                results = list(ex.map(lambda k: _safe(engine, one, k), range(len(batches))))
        cand = dict(cached)
        for k, reply in results:
            if not isinstance(reply, dict):
                continue
            notes_all += [str(n) for n in reply.get("notes") or []][:10]
            for f in reply.get("scenes") or []:
                sid = str((f or {}).get("id"))
                if sid in todo and isinstance(f, dict):
                    f = json.loads(json.dumps(f))
                    f["id"], f["dur"] = sid, specs[sid]["dur"]
                    for key in SB.DIRECTOR_KEYS:
                        if key in specs[sid]:
                            f[key] = specs[sid][key]
                    w = []
                    SB.clean_scene(f, kinds, cast_ids, biomes, w, moves, catalog)
                    cand[sid] = f
        if not cand:
            continue
        pdir = root / f"p{attempt}"
        rep = _cached_report(pdir, list(cand), preset=cfg.get("preset")) if cached and set(cand) <= set(cached) else {}
        if not rep:
            shutil.rmtree(pdir, ignore_errors=True)
            _say(engine, f"repair {attempt}/2 — previews of {len(cand)} fixes, 3 stills each")
            try:
                rep = _render(engine, _video({"cast": board.get("cast", []), "moments": [{"id": 0, "scenes": list(cand.values())}]}, preset=cfg.get("preset")),
                              pdir, ["--preview-frac", REPAIR_FRACS, "--w", str(cfg["preview_w"]), "--h", str(cfg["preview_h"]),
                                     "--quality", "draft"], f"repair previews {attempt}")
            except Exception as e:                                 # noqa: BLE001
                _say(engine, f"repair previews failed — {str(e)[:160]}")
                continue
        else:
            _say(engine, f"repair {attempt}/2 — previews of {len(cand)} fixes kept from the interrupted run")
        try:
            (pdir / "cand.json").write_text(json.dumps(cand, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        ok = _preview_ok(rep)
        stills = {str(sc.get("id")): sc.get("stills") or [] for sc in rep.get("scenes") or []}
        for sid, f in cand.items():
            if ok.get(sid) == []:
                fixed[sid] = f
                summary["fixes"][sid] = f"re-framed ({(f.get('camera') or {}).get('move')})"
            else:
                last_why[sid] = ok.get(sid) or ["not previewed"]
                if stills.get(sid):
                    frames[sid] = stills[sid]                       # the retry looks at the failed fix
        todo = [sid for sid in todo if sid not in fixed]
    # the deterministic rescue: nothing black ships
    if todo:
        _say(engine, f"repair — {len(todo)} shot(s) still black: a safe hero framing for each")
        res1 = {sid: rescue_spec(specs[sid]) for sid in todo}
        try:
            rep = _cached_report(root / "p_rescue", list(res1), preset=cfg.get("preset"))
            if not rep:
                shutil.rmtree(root / "p_rescue", ignore_errors=True)
                rep = _render(engine, _video({"cast": board.get("cast", []), "moments": [{"id": 0, "scenes": list(res1.values())}]}, preset=cfg.get("preset")),
                              root / "p_rescue", ["--preview-frac", REPAIR_FRACS, "--w", str(cfg["preview_w"]), "--h",
                                                  str(cfg["preview_h"]), "--quality", "draft"], "repair rescue previews")
            ok = _preview_ok(rep)
        except Exception as e:                                     # noqa: BLE001
            _say(engine, f"repair rescue previews failed — {str(e)[:160]}")
            ok = {}
        for sid, f in res1.items():
            if ok.get(sid) != []:                                   # still dark: open the exposure right up
                f.setdefault("look", {})["exposure"] = max(1.8, float(f["look"].get("exposure", 1.0) or 1.0))
                summary["unfixed"].append(sid)
            fixed[sid] = f
            summary["rescued"] += 1
            summary["fixes"][sid] = f"rescued ({f['camera'].get('move')})" + ("" if ok.get(sid) == [] else " — still dark in preview")
    if not fixed:
        return board, mp4, summary
    # final render of the fixed shots, their clips replaced
    fdir2 = root / "final"
    shutil.rmtree(fdir2, ignore_errors=True)
    new_board = json.loads(json.dumps(board))
    for m in new_board["moments"]:
        m["scenes"] = [fixed.get(s["id"], s) for s in m["scenes"]]
    fx = [s for s in _all_scenes(new_board) if s["id"] in fixed]
    _say(engine, f"repair — rendering {len(fx)} fixed scenes at 1920x1080")
    n = len(fx)
    rep = _render(engine, _video({"cast": new_board.get("cast", []), "moments": [{"id": 0, "scenes": fx}]}, cfg["sub"], preset=cfg.get("preset")),
                  fdir2, ["--quality", "final", "--force"], "repair final render", n,
                  lambda k: _say(engine, f"repair — rendered {k}/{n} fixed scenes"))
    keep = job / "threed" / "final" / "_before_repair"
    keep.mkdir(parents=True, exist_ok=True)
    done = 0
    for sc in rep.get("scenes") or []:
        sid = str(sc.get("id"))
        if sc.get("mp4") and Path(sc["mp4"]).exists():
            dst = job / "threed" / "final" / f"{sid}.mp4"
            if mp4.get(sid) and Path(mp4[sid]).exists() and not (keep / f"{sid}.mp4").exists():
                shutil.copy2(mp4[sid], keep / f"{sid}.mp4")
            shutil.copy2(sc["mp4"], dst)
            mp4[sid] = str(dst)
            done += 1
            after = measure_clip(engine, str(dst), th)
            engine.log(f"  3D repair: {sid} — {', '.join(meas[sid][1])} -> {summary['fixes'].get(sid)}; now "
                       + (", ".join(after[1]) if after[1] else "reads (p90 " + "/".join(f"{x['p90']:.0f}" for x in after[0] if x) + ")"))
            summary.setdefault("after", {})[sid] = after
        else:
            for m in new_board["moments"]:                          # not rendered: keep the old spec with its clip
                m["scenes"] = [specs[s["id"]] if s["id"] == sid else s for s in m["scenes"]]
    summary["fixed"] = done
    summary["notes"] = notes_all[:40]
    (root / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    # the job remembers the repaired board: the cached review, the final render stamp, board_final
    try:
        rf = job / "threed" / "board_reviewed.json"
        if rf.exists():
            got = json.loads(rf.read_text(encoding="utf-8"))
            got["board"] = new_board
            rf.write_text(json.dumps(got, indent=1, ensure_ascii=False), encoding="utf-8")
        st = job / "threed" / "final" / "stamp.json"
        key = hashlib.sha1(json.dumps([_video(new_board, cfg["sub"], preset=cfg.get("preset"))], sort_keys=True).encode()).hexdigest()[:12]
        st.write_text(json.dumps({"key": key, "mp4": mp4}, indent=1), encoding="utf-8")
        (job / "threed" / "board_final.json").write_text(json.dumps(new_board, indent=1, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError) as e:
        _say(engine, f"repair: could not save the repaired board — {str(e)[:120]}")
    _say(engine, f"repair done — {done} of {len(flagged)} black/empty scenes replaced ({summary['rescued']} by the safe framing)")
    return new_board, mp4, summary


def _join(engine, parts: list, out: Path, want: float, dissolves: list = None) -> bool:
    """the scenes of one moment joined into one clip, exactly as long as its words; `dissolves[i]` = a cross-fade of XF
    s between part i and i + 1 (its incoming shot was rendered XF longer, so the length still adds up)"""
    if dissolves and any(dissolves):
        if _join_xfade(engine, parts, out, want, dissolves):
            return True
        engine.log(f"  3D: {out.name}: the dissolve could not be made — joined with cuts")
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{str(Path(p).resolve()).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'\n"
                           for p in parts), encoding="utf-8")
    tmp = out.with_suffix(".part.mp4")
    ff = os.environ.get("FFMPEG") or "ffmpeg"
    r = subprocess.run([ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                        "-movflags", "+faststart", str(tmp)], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    lst.unlink(missing_ok=True)
    got = engine._video_dur(tmp) if tmp.exists() else 0.0
    if r.returncode != 0 or got < want - 0.2:
        tmp.unlink(missing_ok=True)
        engine.log(f"  3D: joining {out.name} failed ({(r.stderr or '').strip()[:120]}, {got:.1f}/{want:.1f} s)")
        return False
    os.replace(tmp, out)
    return True


def _join_xfade(engine, parts: list, out: Path, want: float, dissolves: list) -> bool:
    ff = os.environ.get("FFMPEG") or "ffmpeg"
    durs = [engine._video_dur(Path(p)) for p in parts]
    if not all(d > XF + 0.1 for d in durs):
        return False
    chains, cur, length = [], "v0", durs[0]
    for i, p in enumerate(parts):
        chains.append(f"[{i}:v]fps=30,format=yuv420p,setpts=PTS-STARTPTS,settb=AVTB[v{i}]")   # one timebase for all
    for i in range(1, len(parts)):
        nxt = f"x{i}"
        if i - 1 < len(dissolves) and dissolves[i - 1]:
            chains.append(f"[{cur}][v{i}]xfade=transition=fade:duration={XF}:offset={max(0.0, length - XF):.4f},settb=AVTB[{nxt}]")
            length += durs[i] - XF
        else:
            chains.append(f"[{cur}][v{i}]concat=n=2:v=1:a=0,settb=AVTB[{nxt}]")
            length += durs[i]
        cur = nxt
    tmp = out.with_suffix(".part.mp4")
    cmd = [ff, "-y", "-v", "error"]
    for p in parts:
        cmd += ["-i", str(Path(p).resolve())]
    cmd += ["-filter_complex", ";".join(chains), "-map", f"[{cur}]", "-an", "-c:v", "libx264", "-preset", "slow",
            "-crf", "16", "-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries",
            "bt709", "-color_trc", "bt709", "-r", "30", "-movflags", "+faststart", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    got = engine._video_dur(tmp) if tmp.exists() else 0.0
    if r.returncode != 0 or got < want - 0.2:
        tmp.unlink(missing_ok=True)
        engine.log(f"  3D: dissolving {out.name} failed ({(r.stderr or '').strip()[:120]}, {got:.1f}/{want:.1f} s)")
        return False
    os.replace(tmp, out)
    return True


# ── v3: fern's flash cut where a 3D clip meets real footage (REF_FERN X1: a 1-frame punch-in + a negative frame) ────
EDGE_GAP_S = 1.0          # footage counts as the neighbour when >= this much of it plays right before / after the clip
EDGE_PUNCH = 1.6          # the punched-in frame: the centre 1/1.6 of the picture, blown up and blurred
EDGE_LIFT = 0.06          # the negative frame a touch lifted (fern: negate + brightness 0.08 on a darker grade)


def _edge_flags(t0: float, t1: float, spans: list, total: float) -> tuple:
    """(head, tail): real footage plays right before / right after the 3D clip [t0, t1] — a stretch of >= EDGE_GAP_S
    that no other scene ([(a, b)] of the timeline: graphics, maps, the other 3D clips) covers"""
    def free(a, b):
        return not any(x < b - 0.05 and y > a + 0.05 for x, y in spans)
    head = t0 >= EDGE_GAP_S and free(t0 - EDGE_GAP_S, t0)
    tail = total - t1 >= EDGE_GAP_S and free(t1, t1 + EDGE_GAP_S)
    return bool(head), bool(tail)


def _known_footage(engine, job: Path, sents: list = None):
    """[(a, b)] — where real footage is KNOWN to play: archive_reserve's kept sentences (threed/archive.json) and the
    sentence of every real clip the footage step placed (make_video._footage_lines); None when that cannot be told.
    NOCTURNE e2e (4 Oct 2026): a director's footage slot with no clip for its words is covered by HOLDING the 3D clips
    around it, so a flash cut baked into their edge frames froze into 2-3 s of negative picture — the flash goes only
    where footage is known to follow (or come before)."""
    spans = []
    try:
        arch = json.loads((Path(job) / "threed" / "archive.json").read_text(encoding="utf-8"))
        spans += [(float(x["t0"]), float(x["t1"])) for x in arch.get("spans") or []]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    try:
        line_at = engine._footage_lines(job) or {}
        if sents is None:
            sents = sentences(engine, job, Path(job) / "subs.srt")
    except Exception:                                              # noqa: BLE001 - unknown: the old rule
        return spans or None
    if not line_at and not spans:
        try:                                      # real clips that cannot be placed on a sentence: unknown, the old rule
            rows = json.loads((Path(job) / "youtube" / "clips.json").read_text(encoding="utf-8"))
            if any(isinstance(r, dict) and r.get("path") for r in rows or []):
                return None
        except (OSError, ValueError, TypeError):
            pass                                  # no clips at all: no footage, no flash
    for t in line_at.values():
        try:
            t = float(t)
        except (TypeError, ValueError):
            continue
        hit = [(float(a), float(b)) for a, b, _ in sents or [] if float(a) - 0.6 <= t <= float(b)]
        spans += hit or [(t, t + 2.0)]
    return spans


def _near_footage(known: list, a: float, b: float) -> bool:
    return any(x < b - 0.05 and y > a + 0.05 for x, y in known or [])


def _stamp_edge(stamp: Path):
    """the flash-cut flags a clip's stamp recorded ((head, tail)), None when it has none"""
    try:
        e = json.loads(Path(stamp).read_text(encoding="utf-8")).get("edge")
    except (OSError, ValueError, AttributeError):
        return None
    return (bool(e[0]), bool(e[1])) if isinstance(e, list) and len(e) == 2 and any(e) else None


def _frame_info(path: Path) -> tuple:
    """(frames, width, height) of a clip's video stream, (0, 0, 0) when it cannot be probed"""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                              "stream=nb_read_packets,width,height", "-of", "json", str(path)], capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=120).stdout
        st = (json.loads(out or "{}").get("streams") or [{}])[0]
        return int(st.get("nb_read_packets") or 0), int(st.get("width") or 0), int(st.get("height") or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0, 0, 0


def _edge_fx(engine, clip: Path, head: bool, tail: bool) -> bool:
    """fern's flash cut on this 3D clip's own frames (REF_FERN X1, sheet T04): footage after it -> its last-but-one
    frame punched in 1.6x and blurred, its last frame a negative; footage before it -> its first frame a negative. One
    ffmpeg pass on this clip only; the frame count and the length stay. -> True when the clip was rewritten."""
    if not (head or tail):
        return False
    clip = Path(clip)
    n, w, h = _frame_info(clip)
    if n < 8 or w < 16 or h < 16:
        return False
    neg = [k for k, on in ((0, head), (n - 1, tail)) if on]
    neg_x = "+".join(f"eq(n,{k})" for k in neg)
    chain = f"negate=enable='{neg_x}',eq=brightness={EDGE_LIFT}:enable='{neg_x}'"
    if tail:
        k = n - 2
        cw, ch = max(2, int(w / EDGE_PUNCH) // 2 * 2), max(2, int(h / EDGE_PUNCH) // 2 * 2)
        graph = (f"[0:v]split=2[a][b];[b]crop={cw}:{ch},scale={max(2, w // 4 // 2 * 2)}:{max(2, h // 4 // 2 * 2)},"
                 f"boxblur=2:1,scale={w}:{h}[p];[a][p]overlay=0:0:enable='eq(n,{k})'[c];[c]{chain}[v]")
    else:
        graph = f"[0:v]{chain}[v]"
    ff = os.environ.get("FFMPEG") or "ffmpeg"
    tmp = clip.with_suffix(".edge.mp4")
    cmd = [ff, "-y", "-v", "error", "-i", str(clip), "-filter_complex", graph, "-map", "[v]", "-an", "-c:v", "libx264",
           "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", str(tmp)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    except (OSError, subprocess.SubprocessError) as e:
        tmp.unlink(missing_ok=True)
        engine.log(f"  3D: {clip.name}: the flash cut could not be made ({str(e)[:100]}) — the clean cut stays")
        return False
    got = _frame_info(tmp)[0] if tmp.exists() else 0
    if r.returncode != 0 or got != n:
        tmp.unlink(missing_ok=True)
        engine.log(f"  3D: {clip.name}: the flash cut could not be made ({(r.stderr or '').strip()[:120]}, "
                   f"{got}/{n} frames) — the clean cut stays")
        return False
    os.replace(tmp, clip)
    return True


def _map_cap(segs: list, cfg: dict, log) -> list:
    """maps stay short in a 3D video (look.threed.map_max_s): a longer map keeps its first map_max_s seconds (its
    route and labels) and the 3D takes the rest"""
    cap = float(cfg.get("map_max_s") or 0)
    if cap <= 0:
        return segs
    out = []
    for a, p, d in segs:
        if Path(str(p)).name.startswith("map_") and float(d) > cap + 0.05:
            log(f"3D: {Path(str(p)).name} kept to {cap:.1f} s of its {float(d):.1f} s (the 3D takes the rest)")
            out.append((a, p, cap))
        else:
            out.append((a, p, d))
    return out


LOCK_NAME = "lock.json"


def _read_lock(job: Path):
    """the finished 3D of a job (threed/lock.json): its clips on the timeline — used as they are when every clip still
    exists (a sound- or assembly-only re-run never re-plans, re-directs or re-renders a finished video)"""
    f = job / "threed" / LOCK_NAME
    if not f.exists():
        return None
    try:
        lk = json.loads(f.read_text(encoding="utf-8"))
        clips = [(float(a), str(p), float(d)) for a, p, d in lk.get("clips") or []]
    except (OSError, ValueError, TypeError):
        return None
    if not clips or not all(Path(p).exists() for _, p, _ in clips):
        return None
    lk["clips"] = clips
    return lk


def _lock_preset(job: Path) -> set:
    """the look preset(s) the job's final 3D was rendered with (threed/final/report.json: the engine reports
    load.look.preset; none = documentary); empty when unknown"""
    try:
        rep = json.loads((job / "threed" / "final" / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {(((x.get("load") or {}).get("look") or {}).get("preset") or "documentary")
            for x in rep.get("scenes") or [] if isinstance(x, dict) and x.get("load")}


def _apply_lock(segs: list, lk: dict) -> list:
    clips = lk["clips"]
    fixed = {str(p): (float(a), float(d)) for a, p, d in lk.get("timeline") or [] if not Path(str(p)).name.startswith("threed_")}
    kept = []
    for x in segs:
        pth = str(x[1])
        if pth in fixed:                                           # a map the 3D shortened keeps the locked length
            kept.append((fixed[pth][0], x[1], fixed[pth][1]))
        elif not any(float(x[0]) < a + d - 0.05 and float(x[0]) + float(x[2]) > a + 0.05 for a, _, d in clips):
            kept.append(x)
    return sorted(kept + list(clips), key=lambda y: float(y[0]))


def write_lock(job: Path, clips: list, timeline: list = None) -> None:
    f = job / "threed" / LOCK_NAME
    f.write_text(json.dumps({"version": 1, "written": time.strftime("%Y-%m-%d %H:%M:%S"),
                             "note": "the finished 3D of this video: re-runs use these clips as they are; delete this "
                                     "file to plan, direct and render the 3D again",
                             "clips": [[float(a), str(p), float(d)] for a, p, d in clips],
                             "timeline": [[float(a), str(p), float(d)] for a, p, d in (timeline or [])]}, indent=1),
                 encoding="utf-8")


def relock(engine, job: Path, board: dict, mp4: dict) -> list:
    """re-join every moment from the current scene clips (after a repair replaced some) and write the lock"""
    root = job / "threed"
    added = []
    known = False                                 # _known_footage, looked up once when a stamp has a flash
    for m in board["moments"]:
        parts = [mp4.get(s["id"]) for s in m["scenes"]]
        if not parts or not all(parts) or not all(Path(p).exists() for p in parts):
            _say(engine, f"moment {m['id']} ({m['t0']:.1f}-{m['t1']:.1f} s) is missing a scene — left out of the lock")
            continue
        dur = m["t1"] - m["t0"]
        clip = root / f"threed_{int(m['id']):02d}.mp4"
        dissolves = [(s.get("transition") or {}).get("out") == "dissolve" for s in m["scenes"][:-1]]
        stamp = clip.with_suffix(".json")
        edge = _stamp_edge(stamp) or (False, False)   # v3: the flash cut the assembly gave this clip stays (same neighbours)
        if any(edge):                                 # ...where real footage is known to play next to it (_known_footage)
            if known is False:
                known = _known_footage(engine, job)
            if known is not None:
                edge = (edge[0] and _near_footage(known, float(m["t0"]) - EDGE_GAP_S, float(m["t0"])),
                        edge[1] and _near_footage(known, float(m["t1"]), float(m["t1"]) + EDGE_GAP_S))
        base = [parts, [os.path.getmtime(p) for p in parts], m["t0"], m["t1"], dissolves]
        sig = hashlib.sha1(json.dumps(base + ([["edge", list(edge)]] if any(edge) else [])).encode()).hexdigest()[:12]
        ok = clip.exists() and stamp.exists()
        if ok:
            try:
                ok = json.loads(stamp.read_text(encoding="utf-8")).get("sig") == sig
            except (OSError, ValueError):
                ok = False
        if not ok and not _join(engine, parts, clip, dur, dissolves):
            continue
        if not ok and any(edge) and not _edge_fx(engine, clip, *edge):
            edge = (False, False)
            sig = hashlib.sha1(json.dumps(base).encode()).hexdigest()[:12]
        stamp.write_text(json.dumps(dict({"sig": sig, "t0": m["t0"], "t1": m["t1"], "scenes": [s["id"] for s in m["scenes"]],
                                          "words": " ".join(str(w[0]) for w in m.get("words") or [])[:400]},
                                         **({"edge": list(edge)} if any(edge) else {})), ensure_ascii=False),
                         encoding="utf-8")
        added.append((float(m["t0"]), str(clip), float(dur)))
    # the lock's timeline (the other scenes as the 3D left them: a map it shortened keeps its locked length) stays;
    # its 3D entries become the clips just joined (D2: relock used to write an empty timeline, and the next assembly
    # then dropped every map a 3D clip overlapped)
    old = []
    try:
        old = json.loads((root / LOCK_NAME).read_text(encoding="utf-8")).get("timeline") or []
    except (OSError, ValueError):
        old = []
    timeline = None
    if old:
        keep = [(float(a), str(p), float(d)) for a, p, d in old if not Path(str(p)).name.startswith("threed_")]
        timeline = sorted(keep + list(added), key=lambda x: x[0])
    write_lock(job, added, timeline)
    _say(engine, f"locked — {len(added)} clips on the timeline written to threed/{LOCK_NAME}"
                 + (f" (the timeline of {len(timeline)} scenes kept)" if timeline else ""))
    return added


def _reset_usage() -> None:
    for k in USAGE:
        USAGE[k] = [] if isinstance(USAGE[k], list) else 0.0 if isinstance(USAGE[k], float) else 0


def _usage_line() -> str:
    tok = USAGE["in_tokens"] + USAGE["cache_tokens"]
    return (f"Claude: {USAGE['director']} director + {USAGE['review']} review calls, {USAGE['rounds']} review round(s)"
            + (f", {tok / 1000:.0f}k in / {USAGE['out_tokens'] / 1000:.0f}k out tokens" if tok or USAGE["out_tokens"] else
               f", ~{USAGE['in_chars'] / 3200:.0f}k in / ~{USAGE['out_chars'] / 3200:.0f}k out tokens (estimated)")
            + (f", ${USAGE['cost_usd']:.2f} at API prices" if USAGE["cost_usd"] else ""))


# ── one job, one runner (D2): a flock on <job>/threed/.runner.lock while the 3D of a job is being made or changed ─────
RUNNER_LOCK = ".runner.lock"


class JobBusy(RuntimeError):
    pass


@contextlib.contextmanager
def job_lock(job: Path, who: str, wait: bool = False, engine=None):
    """the 3D step of a Frontier run, and every threed.py command that writes a job (run, board, repair, lock, qa, redo)
    hold this lock; `wait` = queue behind the holder (a Frontier run), else raise JobBusy (a CLI command refuses). The
    lock dies with its process (flock / msvcrt), so a crash never leaves the job locked."""
    root = Path(job) / "threed"
    root.mkdir(parents=True, exist_ok=True)
    f = open(root / RUNNER_LOCK, "a+", encoding="utf-8")
    try:
        import fcntl
        grab = lambda: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)            # noqa: E731
        drop = lambda: fcntl.flock(f, fcntl.LOCK_UN)                           # noqa: E731
        busy = (BlockingIOError, OSError)
    except ImportError:                                            # Windows
        import msvcrt
        grab = lambda: (f.seek(0), msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1))   # noqa: E731
        drop = lambda: (f.seek(0), msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1))   # noqa: E731
        busy = (OSError,)
    said = False
    while True:
        try:
            grab()
            break
        except busy:
            try:
                f.seek(0)
                holder = f.read().strip() or "another runner"
            except OSError:
                holder = "another runner"
            if not wait:
                f.close()
                raise JobBusy(holder)
            if not said and engine is not None:
                _say(engine, f"waiting for {holder} to finish with this job (one job, one runner)")
                said = True
            time.sleep(5)
    try:
        f.seek(0)
        f.truncate()
        f.write(f"{who} (pid {os.getpid()}, since {time.strftime('%H:%M:%S')})\n")
        f.flush()
        yield
    finally:
        try:
            f.seek(0)
            f.truncate()
            f.flush()
        except OSError:
            pass
        try:
            drop()
        except OSError:
            pass
        f.close()


def _job_active(job: Path, quiet_s: float = 90.0) -> str:
    """a Frontier run working on this job right now (its assembly holds no 3D lock): a file of the job's working
    folders written in the last `quiet_s` seconds -> its name, else ''"""
    now = time.time()
    for d in (job, job / "segments", job / "threed", job / "threed" / "final", job / "clips", job / "maps", job / "motion"):
        try:
            for p in d.iterdir():
                if p.name.startswith("._") or p.name in (RUNNER_LOCK, ".DS_Store") or p.is_dir():
                    continue
                if now - p.stat().st_mtime < quiet_s:
                    return str(p.relative_to(job))
        except OSError:
            continue
    return ""


def add_to_timeline(segs: list, srt: Path, job: Path, style: str, force: bool, workers: int = 1,
                    engine=None, total: float = 0.0, until: str = "final") -> list:
    """The 3D scenes of this video, dropped into the graphics timeline. Never costs the video: anything going wrong
    leaves the timeline as it was (footage fills the time). until="review": stop after the review (no final render,
    the timeline comes back unchanged) — for testing the director. Holds the job's runner lock (a `threed.py redo` on
    the same job is waited for, never mixed in)."""
    if engine is None:
        import make_video as engine
    if not enabled(engine, style):
        return segs
    held = job_lock(job, "the Frontier run's 3D step", wait=True, engine=engine)
    try:
        held.__enter__()
    except OSError as e:                                          # an unwritable job folder: the 3D as before
        _say(engine, f"runner lock unavailable ({str(e)[:80]}) — going on without it")
        held = None
    try:
        return _add_to_timeline(segs, srt, job, style, force, engine, total, until)
    finally:
        if held is not None:
            held.__exit__(None, None, None)


def _add_to_timeline(segs: list, srt: Path, job: Path, style: str, force: bool, engine, total: float,
                     until: str) -> list:
    lk = _read_lock(job)
    if lk and not force:
        out = _apply_lock(segs, lk)
        _say(engine, f"locked — {len(lk['clips'])} finished 3D clips used as they are (no planning, director, review or "
                     f"render; delete threed/{LOCK_NAME} to redo the 3D)")
        try:                                                       # autostyle v2: a changed look preset is not re-rendered
            want = _cfg(engine, style).get("preset") or "documentary"
            was = _lock_preset(job)
            if was and was != {want}:
                _say(engine, f"WARNING: the locked 3D was rendered in the look preset {', '.join(sorted(was))}, this style "
                             f"asks for {want} — delete threed/{LOCK_NAME} (or force the 3D) to render it in the new look")
        except Exception:                                          # noqa: BLE001 (a note, never a failure)
            pass
        return out
    t_start = time.time()
    _reset_usage()
    cfg = _cfg(engine, style)
    _v6 = (((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}).get("v6")
    _CLOUD3D["style"] = style if isinstance(_v6, dict) and _v6.get("cloud3d") else None   # cloud3d opt-in (threed_cloud.py)
    if not RENDER.exists():
        _say(engine, "the engine is missing (threed/render.py) — install Frontier again")
        return segs
    if not srt.exists():
        return segs
    total = total or engine._audio_dur(job / "audio.mp3")
    root = job / "threed"
    root.mkdir(parents=True, exist_ok=True)
    title = ""
    try:
        title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError):
        pass
    engine.step("3D scenes (Claude directs and reviews, the GPU renders)")
    sents = sentences(engine, job, srt)
    if not sents:
        _say(engine, "no narration to put 3D on")
        return segs
    segs_in = segs                                # a failed 3D gives the other scenes back untouched (maps too)
    segs = _map_cap(segs, cfg, engine.log)
    # v3: the sentences kept for real archival (look.threed.archive_share; [] = today) are occupied while the 3D is
    # planned and never reach the timeline: footage fills them, each clip on its own sentence
    wc = word_clock(engine, job, srt)
    ainfo = {}
    arch = archive_reserve(engine, job, sents, cfg, segs=segs, total=total, words=wc, info=ainfo) \
        if cfg.get("archive_share") else []
    # FILM 1 (5 Oct 2026): the moments are planned exactly as before on the WHOLE kept sentences; the tail a trimmed
    # archival span gave back (archive_reserve: one clip never holds a long sentence) then becomes 3D on its own
    moments, dropped = plan_moments(segs + (ainfo.get("full") or arch), sents, total, cfg, log=engine.log, words=wc)
    if cfg.get("budget") == "v6":                 # engine v6: hook 45-60 s + ONE set piece per chapter (VISUAL_SYSTEMS 3.5)
        try:
            from visual6 import threed_plan as v6tp
            v6r = None
            try:                                  # gates 10-14: continuous spans cut on acoustic onsets; only graphics UNDER a span give way
                from visual6 import threed_cuts as v6c
                v6r = v6c.for_threed(job, segs + (ainfo.get("full") or arch), total, cfg, wc, PROTECTED, log=engine.log)
            except Exception as e_:               # noqa: BLE001 - the v6 plan as before
                _say(engine, f"v6 3D cuts: skipped — {type(e_).__name__}: {str(e_)[:140]}")
            if v6r:
                tp_, moments, dropped = v6r
            else:
                tp_ = v6tp.plan(*v6tp.load(job))
            (job / "threed").mkdir(exist_ok=True)
            (job / "threed" / "threed_plan.json").write_text(json.dumps(tp_, indent=1, ensure_ascii=False), encoding="utf-8")
            if not v6r:
                moments = v6tp.clip_moments(moments, tp_)  # each kept moment carries fps / sub / set / relight / disclosure
            _say(engine, f"v6 3D budget: {len(moments)} moment(s) kept (hook + one set piece per chapter)")
        except Exception as e:                    # noqa: BLE001 - the full 3D plan instead
            _say(engine, f"v6 3D budget: skipped — {type(e).__name__}: {str(e)[:140]}")
    if ainfo.get("trimmed_s"):
        moments = _add_tails(moments, ainfo["full"], arch, sents, wc, engine.log, total=total,
                             starts=[float(x[0]) for x in segs if str(x[1]) not in set(dropped)] + [float(a) for a, _, _ in arch])
    if not moments:
        _say(engine, "no stretch of narration is free for 3D this time")
        return segs_in
    notes = load_beats(engine, job, moments, sents)
    (root / "moments.json").write_text(json.dumps(moments, indent=1, ensure_ascii=False), encoding="utf-8")
    base = [x for x in segs if str(x[1]) not in set(dropped)]
    context = _context(base, moments, total, sents, **({"arch": arch} if arch else {}))
    catalog = _load_catalog(cfg)
    photos = {}
    if cfg.get("photos"):                         # v3: real photos for the archive.* props (off by default)
        try:
            photos = photo_pool(engine, job, title, sents, cfg, catalog)
        except Exception as e:                                     # noqa: BLE001 - photos are a bonus
            _say(engine, f"photos skipped — {type(e).__name__}: {str(e)[:160]}")
    if cfg.get("films"):                          # FILM 2: real newsreel for the 3D's screens (NOCTURNE; off by default)
        try:
            photos.update(film_pool(engine, job, title, sents, cfg, catalog,
                                    subjects=[v.get("subject") for v in photos.values() if isinstance(v, dict) and v.get("subject")] or None))
        except Exception as e:                                     # noqa: BLE001 - newsreels are a bonus
            _say(engine, f"films skipped — {type(e).__name__}: {str(e)[:160]}")
    try:
        board = direct(engine, job, style, title, moments, sents, context, cfg, catalog, force, notes=notes,
                       **({"photos": photos} if photos else {}))
        board = review(engine, job, style, title, board, sents, context, cfg, catalog, force)
        if board.get("look") in getattr(SB, "FILM_LOOKS", ()):   # FILM: papers / caps / layers on the review's rewrites
            warn = []
            SB.film_repairs(board, warn, (engine.STYLE_INFO.get(style) or {}).get("language") or "English")
            for w in warn:
                engine.log(f"  3D: {w}")
        for m in board["moments"]:                # a dissolve joins two shots of one moment, both sides said so
            warn = []
            SB.pair_dissolves(m["scenes"], warn, m["id"])
            for w in warn:
                engine.log(f"  3D: {w}")
        try:                                      # gates (10-14): the truth gate on the 3D's own on-screen texts
            from gates import truth as _truth     # (scene labels, paper labels, painted names, clock faces)
            board = _truth.gate_board(engine, job, board, style, title)
        except Exception as e:                    # noqa: BLE001 - a gate never costs the 3D
            engine.log(f"  truth gate (3D): skipped ({str(e)[:120]})")
        if until == "review":
            el = int(time.time() - t_start)
            _say(engine, f"stopped after the review ({_usage_line()}; {el // 60}:{el % 60:02d})")
            (root / "usage.json").write_text(json.dumps(dict(USAGE, seconds=el, until="review"), indent=1),
                                             encoding="utf-8")
            return segs
        mp4 = final_render(engine, job, board, cfg, force)
        try:                                      # nothing black ships: a failed repair never costs the video
            board, mp4, _rs = repair_pass(engine, job, board, mp4, cfg, catalog, sents, title, style)
        except (Exception, SystemExit) as e:      # noqa: BLE001
            _say(engine, f"repair skipped — {type(e).__name__}: {str(e)[:200]}")
        if cfg.get("qa_redo"):                    # D2: the final film gets a second look before it is assembled
            try:
                (root / "board_final.json").write_text(json.dumps(board, indent=1, ensure_ascii=False), encoding="utf-8")
                _save_board(job, board, mp4, cfg)
                q = qa_pass(engine, job, title, cfg, sents)
                bad = {k: dict(v) for k, v in (q.get("flags") or {}).items()
                       if int(v.get("severity", 2)) >= int(cfg.get("qa_min_severity") or 3)}
                if bad:
                    redo_pass(engine, job, title, style, cfg, catalog, sents, bad)
                    board = json.loads((root / "board_final.json").read_text(encoding="utf-8"))
                    mp4 = _final_map(job, board)
            except (Exception, SystemExit) as e:  # noqa: BLE001 - the film as it was
                _say(engine, f"qa / redo skipped — {type(e).__name__}: {str(e)[:200]}")
    except (Exception, SystemExit) as e:                           # noqa: BLE001 - 3D is never worth the video
        _say(engine, f"skipped this time — {type(e).__name__}: {str(e)[:240]}")
        return segs_in
    (root / "board_final.json").write_text(json.dumps(board, indent=1, ensure_ascii=False), encoding="utf-8")
    _say(engine, f"assembly — joining {len(mp4)} scenes into {len(board['moments'])} clips on the narration")
    added = []
    spans = []                                    # v3 edge_fx: every other scene on the timeline (footage = the rest)
    known = None
    if cfg.get("edge_fx"):
        gone = set(dropped)
        spans = ([(float(a), float(a) + float(d)) for a, p, d in segs if str(p) not in gone]
                 + [(float(x["t0"]), float(x["t1"])) for x in board["moments"]
                    if x["scenes"] and all(mp4.get(s["id"]) for s in x["scenes"])])
        known = _known_footage(engine, job, sents)
    for m in board["moments"]:
        parts = [mp4.get(s["id"]) for s in m["scenes"]]
        if not parts or not all(parts):
            _say(engine, f"moment {m['id']} ({m['t0']:.1f}-{m['t1']:.1f} s) is missing a scene — footage takes it")
            continue
        dur = m["t1"] - m["t0"]
        clip = root / f"threed_{int(m['id']):02d}.mp4"
        dissolves = [(s.get("transition") or {}).get("out") == "dissolve" for s in m["scenes"][:-1]]
        edge = _edge_flags(float(m["t0"]), float(m["t1"]), spans, total) if spans else (False, False)
        if any(edge) and known is not None:      # the flash only where real footage is known to play (_known_footage)
            edge = (edge[0] and _near_footage(known, float(m["t0"]) - EDGE_GAP_S, float(m["t0"])),
                    edge[1] and _near_footage(known, float(m["t1"]), float(m["t1"]) + EDGE_GAP_S))
        base = [parts, [os.path.getmtime(p) for p in parts], m["t0"], m["t1"], dissolves]
        sig = hashlib.sha1(json.dumps(base + ([["edge", list(edge)]] if any(edge) else [])).encode()).hexdigest()[:12]
        stamp = clip.with_suffix(".json")
        ok = clip.exists() and stamp.exists() and not force
        if ok:
            try:
                ok = json.loads(stamp.read_text(encoding="utf-8")).get("sig") == sig
            except (OSError, ValueError):
                ok = False
        if not ok and not _join(engine, parts, clip, dur, dissolves):
            continue
        if not ok and any(edge) and not _edge_fx(engine, clip, *edge):
            edge = (False, False)                 # the clean cut stays; the next run tries the flash again
            sig = hashlib.sha1(json.dumps(base).encode()).hexdigest()[:12]
        stamp.write_text(json.dumps(dict({"sig": sig, "t0": m["t0"], "t1": m["t1"], "scenes": [s["id"] for s in m["scenes"]],
                                          "words": m.get("text", "")[:400]}, **({"edge": list(edge)} if any(edge) else {})),
                                    ensure_ascii=False), encoding="utf-8")
        added.append((float(m["t0"]), str(clip), float(dur)))
    if not added:
        _say(engine, "no 3D clip made it — footage takes their time")
        return segs_in
    kept = [x for x in segs if str(x[1]) not in set(dropped) and not any(
        float(x[0]) < a + d - 0.05 and float(x[0]) + float(x[2]) > a + 0.05 for a, _, d in added)]
    got = sum(d for _, _, d in added)
    el = int(time.time() - t_start)
    _say(engine, f"{len(added)} clips on the timeline, {got:.0f} s = {100 * got / max(1.0, total):.0f} % of the video "
                 f"({_usage_line()}; {el // 60}:{el % 60:02d})")
    (root / "usage.json").write_text(json.dumps(dict(USAGE, seconds=el, share=round(got / max(1.0, total), 3)),
                                                indent=1), encoding="utf-8")
    out = sorted(kept + added, key=lambda x: float(x[0]))
    try:
        write_lock(job, added, out)
    except OSError as e:
        _say(engine, f"could not write the lock — {str(e)[:120]}")
    return out


# ── post-render QA and the targeted redo (D2, 30 Sep 2026) ────────────────────────────────────────────────────────────
# Robin on the asteroid video: cheap prop-builder heroes, empty grass and sky, a blurry green fly-over, a near-black
# shot — all in the delivered film, because nothing looked at the FINAL clips (the last review round's fixes are
# previewed only by the engine's numbers). `qa` puts 2 frames of every final clip on contact sheets (id, time, words,
# musts, pixel hints) and an Opus pass flags cheap / empty / blurry / wrong / badly framed / dark / broken shots
# (qa.json); `redo` re-directs only the flagged shots' moments with those notes and the frames (the director SEES what
# went wrong), previews the fixes, final-renders them, repair-checks them, re-joins the affected clips and relocks.
QA_FRACS = (0.3, 0.75)
QA_ROWS = 6                        # shots per QA sheet (2 frames + a text panel per row)
QA_SHEETS_PER_CALL = 10            # images per Claude call (the CLI route opens at most 10)
QA_CODES = ("cheap", "empty", "blurry", "wrong", "framing", "dark", "broken")
QA_DIR = "qa"


def _final_map(job: Path, board: dict) -> dict:
    """{shot id: its final clip}: the job's own threed/final/<id>.mp4 first (a copied or moved job keeps working),
    else the render stamp's path"""
    mp4 = {}
    try:
        st = json.loads((job / "threed" / "final" / "stamp.json").read_text(encoding="utf-8"))
        mp4 = {k: v for k, v in (st.get("mp4") or {}).items() if Path(v).exists()}
    except (OSError, ValueError):
        mp4 = {}
    for sc in _all_scenes(board):
        f = job / "threed" / "final" / f"{sc['id']}.mp4"
        if f.exists():
            mp4[sc["id"]] = str(f)
    return mp4


def _grab(mp4: str, t: float, out: Path, w: int = 560, h: int = 315) -> bool:
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([os.environ.get("FFMPEG") or "ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", str(mp4),
                    "-frames:v", "1", "-vf", f"scale={w}:{h}", "-q:v", "3", str(out)], capture_output=True, timeout=90)
    return out.exists() and out.stat().st_size > 1000


def _pixel_hints(path: Path) -> dict:
    """numbers a reviewer can lean on: luma mean / spread, sharpness (variance of the Laplacian on a 320x180 thumb),
    the share of the frame that is flat (a texture-less sky or grass plain)"""
    import numpy as np
    from PIL import Image
    try:
        g = np.asarray(Image.open(path).convert("L").resize((320, 180)), dtype=float)
    except (OSError, ValueError):
        return {}
    lap = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    blk = g[:176, :320].reshape(22, 8, 40, 8).std(axis=(1, 3))
    return {"mean": round(float(g.mean()), 1), "std": round(float(g.std()), 1), "sharp": round(float(lap.var()), 1),
            "flat": round(float((blk < 3.0).mean()), 2)}


def _hint_text(h: list) -> str:
    bits = []
    if h and all(x.get("mean", 99) < 30 for x in h):
        bits.append("very dark")
    if h and all(x.get("std", 99) < 10 for x in h):
        bits.append("almost uniform")
    if h and any(x.get("flat", 0) > 0.7 for x in h):
        bits.append(f"{100 * max(x.get('flat', 0) for x in h):.0f} % flat")
    if h and all(x.get("sharp", 999) < 25 for x in h):
        bits.append("soft / smeared")
    return ", ".join(bits)


def qa_sheets(rows: list, out_stem: Path, fw: int = 560, fh: int = 315, per: int = QA_ROWS) -> tuple:
    """rows [{id, t0, dur, words, shows, frames: [path], hints}] -> sheets of `per` rows: the frames side by side and a
    text panel (id, time in the video, the words under the shot, what it must show, pixel hints) -> ([paths], legend)"""
    from PIL import Image, ImageDraw, ImageFont
    import textwrap
    try:
        font = ImageFont.truetype(str(ROOT / "engine" / "fonts" / "Inter-SemiBold.ttf"), 22)
        small = ImageFont.truetype(str(ROOT / "engine" / "fonts" / "Inter-SemiBold.ttf"), 17)
    except OSError:
        font = small = ImageFont.load_default()
    nf = max([len(r.get("frames") or []) for r in rows] + [1])
    gap, panel = 8, 640
    W = gap + nf * (fw + gap) + panel
    paths, legend = [], []
    for k in range(0, len(rows), per):
        chunk = rows[k:k + per]
        sheet = Image.new("RGB", (W, gap + len(chunk) * (fh + gap)), (16, 16, 16))
        d = ImageDraw.Draw(sheet)
        for r, row in enumerate(chunk):
            y = gap + r * (fh + gap)
            for c in range(nf):
                x = gap + c * (fw + gap)
                fr = (row.get("frames") or [])[c] if c < len(row.get("frames") or []) else None
                if fr and Path(fr).exists():
                    sheet.paste(Image.open(fr).convert("RGB").resize((fw, fh)), (x, y))
                else:
                    d.rectangle([x, y, x + fw, y + fh], fill=(60, 20, 20))
                    d.text((x + 12, y + fh // 2), "NO FRAME", fill=(255, 190, 190), font=font)
            tx = gap + nf * (fw + gap) + 6
            t0 = float(row.get("t0") or 0)
            head = f"{row['id']}   {int(t0 // 60)}:{t0 % 60:04.1f}  ({float(row.get('dur') or 0):.1f} s)"
            d.text((tx, y + 2), head, fill=(240, 226, 190), font=font)
            yy = y + 32
            for ln in textwrap.wrap("“" + str(row.get("words") or "") + "”", 58)[:6]:
                d.text((tx, yy), ln, fill=(205, 205, 195), font=small)
                yy += 21
            if row.get("shows"):
                for ln in textwrap.wrap("MUST SHOW: " + str(row["shows"]), 58)[:4]:
                    d.text((tx, yy), ln, fill=(150, 200, 255), font=small)
                    yy += 21
            if row.get("hint"):
                d.text((tx, min(yy, y + fh - 22)), "pixels: " + row["hint"], fill=(255, 170, 120), font=small)
            legend.append(f"sheet {k // per + 1}, row {r + 1}: {row['id']}")
        pth = Path(f"{out_stem}_{k // per + 1}.jpg")
        pth.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(pth, quality=85)
        paths.append(pth)
    return paths, legend


def _qa_rows(job: Path, board: dict, mp4: dict, sents: list, ids=None, fdir: Path = None) -> list:
    """one row per shot: its final frames at QA_FRACS, the words under it, its musts, pixel hints"""
    words = _scene_words(board, sents)
    shows = _shows_text(board, {})
    fdir = fdir or (job / "threed" / QA_DIR / "frames")
    todo = []
    for m in board["moments"]:
        t = float(m["t0"])
        for sc in m["scenes"]:
            if ids is None or sc["id"] in ids:
                todo.append((sc, t))
            t += float(sc["dur"])

    def one(x):
        sc, t0 = x
        clip = mp4.get(sc["id"])
        frames, hints = [], []
        if clip and Path(clip).exists():
            d = engine_dur(clip) or float(sc["dur"])
            for f in QA_FRACS:
                out = fdir / f"{sc['id']}_{f:.2f}.jpg"
                if _grab(clip, d * f, out):
                    frames.append(str(out))
                    hints.append(_pixel_hints(out))
        return {"id": sc["id"], "t0": round(t0, 2), "dur": sc["dur"], "words": words.get(sc["id"], ""),
                "shows": shows.get(sc["id"], ""), "frames": frames, "pixels": hints, "hint": _hint_text(hints),
                "move": (sc.get("camera") or {}).get("move"), "beat": str(sc.get("beat") or "")[:160]}
    with ThreadPoolExecutor(max_workers=6) as ex:
        return list(ex.map(one, todo))


def engine_dur(mp4) -> float:
    try:
        r = subprocess.run([os.environ.get("FFPROBE") or "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                            "csv=p=0", str(mp4)], capture_output=True, text=True, timeout=60)
        return float((r.stdout or "0").strip() or 0)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0.0


def _qa_parse(raw: str) -> dict:
    """the QA reply: `FLAG id | codes | severity | note | fix`, `OK id id ...`, `SUMMARY ...` lines (JSON broke on the
    narration quoted inside notes: 3 of 6 calls of the first run) — JSON still accepted"""
    flags, ok, summary = [], [], ""
    for ln in (raw or "").splitlines():
        st = ln.strip().strip("`").strip()
        if not st:
            continue
        m = re.match(r"^(?:[-*•]\s*)?FLAG\s*:?\s+(\S+?)\s*\|\s*([^|]*)\|\s*([0-9])\s*\|\s*([^|]*)(?:\|\s*(.*))?$", st, re.I)
        if m:
            codes = [c.strip().lower() for c in re.split(r"[,;\s]+", m.group(2)) if c.strip()]
            flags.append({"id": m.group(1).strip(), "codes": codes, "severity": int(m.group(3)), "note": m.group(4).strip(),
                          "fix": (m.group(5) or "").strip()})
            continue
        m = re.match(r"^(?:[-*•]\s*)?OK\s*:?\s+(.*)$", st, re.I)
        if m:
            ok += [x.strip(",;") for x in m.group(1).split() if x.strip(",;")]
            continue
        m = re.match(r"^SUMMARY\s*:?\s*(.*)$", st, re.I)
        if m:
            summary = m.group(1).strip()
    if not flags and not ok:
        return SB._json_object(raw)                                 # raises when it is neither
    return {"flags": flags, "ok": ok, "summary": summary}


def _qa_prompt(title: str, rows: list, legend: list, notes: str = "") -> str:
    tpl = (ROOT / "director" / "qa.md").read_text(encoding="utf-8")
    if "<!--" in tpl and hasattr(SB, "filter_needs"):             # v3 blocks follow the engine's catalog
        try:
            tpl = SB.filter_needs(tpl, _load_catalog())
        except (OSError, ValueError):
            pass
    txt = "\n".join(f"{r['id']} ({int(float(r['t0']) // 60)}:{float(r['t0']) % 60:04.1f}, {float(r['dur']):.1f} s, "
                    f"{r.get('move')}): \"{r['words']}\"" + (f" | must show: {r['shows']}" if r.get("shows") else "")
                    + (f" | pixels: {r['hint']}" if r.get("hint") else "") + (f" | meant: {r['beat']}" if r.get("beat") else "")
                    for r in rows)
    return (tpl.replace("[TITLE]", title).replace("[SHEET]", "\n".join(legend)).replace("[ROWS]", txt)
            .replace("[NOTES]", (notes or "(none)")[:3000]))


def qa_pass(engine, job: Path, title: str, cfg: dict, sents: list, ids=None, log_every: bool = True) -> dict:
    """the post-render QA of a finished 3D (see above) -> qa.json {flags: {id: {codes, severity, note, fix}}, ...}"""
    root = job / "threed" / QA_DIR
    root.mkdir(parents=True, exist_ok=True)
    board = json.loads((job / "threed" / "board_final.json").read_text(encoding="utf-8"))
    mp4 = _final_map(job, board)
    t0 = time.time()
    rows = _qa_rows(job, board, mp4, sents, ids)
    missing = [r["id"] for r in rows if not r["frames"]]
    _say(engine, f"qa — {len(rows)} shots, {sum(len(r['frames']) for r in rows)} frames of the final clips"
                 + (f"; {len(missing)} without a clip: {', '.join(missing[:6])}" if missing else ""))
    have = [r for r in rows if r["frames"]]
    per_call = QA_ROWS * QA_SHEETS_PER_CALL
    parts = [have[i:i + per_call] for i in range(0, len(have), per_call)]
    notes = _notes_of(job)
    lk = SB.look_text(cfg.get("preset"), "qa") if hasattr(SB, "look_text") else ""
    if lk:
        notes = lk + "\n" + (notes or "")          # the look is intentional (first: the notes are cut at 3000 chars)

    stamp = time.strftime("%H%M%S")

    def one(k):
        chunk = parts[k]
        paths, legend = qa_sheets(chunk, root / f"sheet_{stamp}_{k + 1}")
        prompt = _qa_prompt(title, chunk, legend, notes)
        raw = _look(engine, prompt, paths, cfg["model"], SB.REVIEW_TOKENS)
        (root / f"reply_{stamp}_{k + 1}.txt").write_text(raw or "", encoding="utf-8")
        try:
            return k, _qa_parse(raw), [str(p) for p in paths]
        except (ValueError, json.JSONDecodeError):
            raw = _look(engine, prompt + "\n\nYour previous reply did not follow the OUTPUT format. Answer again: only "
                        "the FLAG / OK / SUMMARY lines.", paths, cfg["model"], SB.REVIEW_TOKENS)
            (root / f"reply_{stamp}_{k + 1}b.txt").write_text(raw or "", encoding="utf-8")
            return k, _qa_parse(raw), [str(p) for p in paths]

    def safe(k):
        try:
            return one(k)
        except (Exception, SystemExit) as e:                        # noqa: BLE001 - its shots are listed as not judged
            _say(engine, f"qa call {k + 1} failed — {type(e).__name__}: {str(e)[:120]}")
            return k, None, []
    _say(engine, f"qa — Claude looks at {len(have)} shots in {len(parts)} call(s)...")
    with ThreadPoolExecutor(max_workers=min(3, max(1, len(parts)))) as ex:
        results = list(ex.map(safe, range(len(parts))))
    by = {r["id"]: r for r in rows}
    flags, ok_ids, sheets, failed = {}, [], [], []
    for res in results:
        if not isinstance(res, tuple) or len(res) != 3 or not isinstance(res[1], dict):
            k = res[0] if isinstance(res, tuple) else None
            failed += [r["id"] for r in (parts[k] if isinstance(k, int) else [])]
            continue
        k, reply, paths = res
        sheets += paths
        for f in reply.get("flags") or reply.get("shots") or []:
            if not isinstance(f, dict) or str(f.get("id")) not in by:
                continue
            codes = [c for c in (f.get("codes") or []) if str(c) in QA_CODES]
            if not codes:
                continue
            sid = str(f["id"])
            r = by[sid]
            flags[sid] = {"codes": codes, "severity": int(_num_s(f.get("severity"), 2)), "note": str(f.get("note") or "")[:400],
                          "fix": str(f.get("fix") or "")[:400], "t0": r["t0"], "dur": r["dur"], "words": r["words"],
                          "frames": r["frames"]}
        ok_ids += [str(x) for x in reply.get("ok") or [] if str(x) in by]
    pixels = {r["id"]: r["pixels"] for r in rows}
    if ids is not None and (root / "qa.json").exists():            # a partial run (named shots, --failed) merges in
        try:
            old = json.loads((root / "qa.json").read_text(encoding="utf-8"))
            flags = {**{k: v for k, v in (old.get("flags") or {}).items() if k not in by}, **flags}
            failed = [x for x in old.get("failed_calls") or [] if x not in by] + failed
            sheets = (old.get("sheets") or []) + sheets
            pixels = {**(old.get("pixels") or {}), **pixels}
            ok_ids = [x for x in old.get("ok") or [] if x not in by] + ok_ids
        except (OSError, ValueError):
            pass
    out = {"version": 1, "written": time.strftime("%Y-%m-%d %H:%M:%S"), "shots": len(board and _all_scenes(board)),
           "looked_at": len(pixels) - len(failed), "flagged": len(flags), "flags": flags, "ok": ok_ids, "failed_calls": failed,
           "no_clip": missing, "sheets": sheets, "pixels": pixels, "seconds": round(time.time() - t0, 1)}
    (root / "qa.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    cnt = {}
    for v in flags.values():
        for c in v["codes"]:
            cnt[c] = cnt.get(c, 0) + 1
    now = {k: v for k, v in flags.items() if k in by}
    _say(engine, f"qa — {len(now)} of the {len(have)} shots looked at flagged"
                 + (f" (the job: {len(flags)} of {out['shots']})" if len(now) != len(flags) else "")
                 + f" ({', '.join(f'{k} {v}' for k, v in sorted(cnt.items(), key=lambda x: -x[1]))})"
                 f"; severity 3: {sum(1 for v in flags.values() if v['severity'] >= 3)} -> threed/{QA_DIR}/qa.json")
    if log_every:
        for sid, v in sorted(flags.items(), key=lambda x: (-x[1]["severity"], x[1]["t0"])):
            engine.log(f"  3D qa: {sid} [{','.join(v['codes'])} s{v['severity']}] {v['note'][:150]}")
    return out


def _num_s(v, d):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def _redo_prompt(title: str, part: dict, flagged: dict, words: dict, legend: list, chk: dict, catalog: dict,
                 lang: str, notes: str, attempt: int, problems: dict = None, look=None) -> str:
    tpl = (ROOT / "director" / "redo.md").read_text(encoding="utf-8")
    if "<!--" in tpl and hasattr(SB, "filter_needs"):             # v3 blocks follow the engine's catalog
        tpl = SB.filter_needs(tpl, catalog)
    scenes = _all_scenes(part)
    ids = {sc["id"] for sc in scenes}
    shots = []
    for sc in scenes:
        if sc["id"] not in flagged:
            continue
        f = flagged[sc["id"]]
        shots.append(f"{sc['id']} ({float(sc['dur']):.2f} s): \"{words.get(sc['id'], '')}\"\n  QA: [{', '.join(f.get('codes') or [])}] "
                     f"{f.get('note', '')}" + (f"\n  QA fix: {f['fix']}" if f.get("fix") else "")
                     + (f"\n  the preview of your last fix: {'; '.join((problems or {}).get(sc['id']) or [])}"
                        if (problems or {}).get(sc["id"]) else ""))
    mids = {m["id"] for m in part["moments"]}
    asked = set(flagged)
    # the asked shots' violations only (plus the moments' own lines): a redo stays targeted — listing every shot of
    # the moment made the director re-cut whole moments to fix shots nobody flagged
    vio = [f"moment {mid}: {x}" for mid, v in (chk.get("moments") or {}).items() if mid in mids for x in v]
    vio += [f"{sid}: {x}" for sid, v in (chk.get("scenes") or {}).items() if sid in ids and sid in asked for x in v]
    moms = "\n".join(f"moment {m['id']}: {m['t0']:.1f}-{m['t1']:.1f} s ({m['t1'] - m['t0']:.1f} s): "
                     + ", ".join(f"{sc['id']} {float(sc['dur']):.1f} s" for sc in m["scenes"]) for m in part["moments"])
    spec = json.dumps({"cast": part.get("cast", []), "moments": [{"id": m["id"], "scenes": [{**SB.render_spec(sc), **{k: sc[k] for k in ("scale", "beat", "shows", "pov", "power") if k in sc}} for sc in m["scenes"]]} for m in part["moments"]]},
                      ensure_ascii=False)
    try:
        mtxt = SB.musts_text(part, chk, mids)
    except Exception:                                              # noqa: BLE001
        mtxt = ""
    return (tpl.replace("[LANGUAGE LINE]", f"Write every text that appears on screen in {lang}.").replace("[TITLE]", title)
            .replace("[ATTEMPT]", str(attempt)).replace("[SHEET]", "\n".join(legend)).replace("[SHOTS]", "\n\n".join(shots))
            .replace("[MOMENTS]", moms).replace("[MUSTS]", mtxt or "(none)")
            .replace("[VIOLATIONS]", "\n".join(vio) or "(none)").replace("[NOTES]", (notes or "(none)")[:4000])
            .replace("[COOKBOOK]", SB.cookbook(catalog, look)).replace("[MOVES DOC]", SB.moves_doc(catalog))
            .replace("[CATALOG]", SB.catalog_text(catalog, look=look)).replace("[SPECS]", spec))


def _redo_verdict(rep: dict, board: dict, catalog: dict, ids: set) -> dict:
    """{id: [problems]} of a preview render of redone shots: black / dark / empty frames, the engine's hard codes
    (camera QA, clipping, the measured no_subject...), the spec hard fails (cheap_hero, no_subject, the musts)"""
    out = {sid: list(v) for sid, v in _preview_ok(rep).items() if sid in ids}
    for sid, lines in _issues(rep).items():
        if sid in ids:
            hard = sorted(_hard(lines))
            if hard:
                out.setdefault(sid, []).extend(f"engine: {h}" for h in hard)
                out[sid] += [ln[:160] for ln in lines if any(h.split(":")[0] in ln for h in hard)][:2]
    chk = SB.board_checks(board, catalog=catalog)
    for sid, v in (chk.get("scenes") or {}).items():
        if sid in ids:
            hard = [x for x in v if str(x).split(":")[0] in SB.SPEC_HARD]
            if hard:
                out.setdefault(sid, []).extend(h[:200] for h in hard[:3])
    return {k: v for k, v in out.items() if v}


REDO_BATCH = 8            # flagged shots per redo director call (2 sheets of frames; the CLI route opens <= 10 images)


def _redo_batches(board: dict, ids: set) -> list:
    """[[moment ids]]: the moments of the asked shots, in film order, <= REDO_BATCH asked shots per call (a moment is
    never split between calls)"""
    out, cur, n = [], [], 0
    for m in board["moments"]:
        k = sum(1 for sc in m["scenes"] if sc["id"] in ids)
        if not k:
            continue
        if cur and n + k > REDO_BATCH:
            out.append(cur)
            cur, n = [], 0
        cur.append(m["id"])
        n += k
    if cur:
        out.append(cur)
    return out


def _merge_cast(board: dict, cast: list) -> None:
    have = {c.get("id"): i for i, c in enumerate(board.get("cast") or []) if isinstance(c, dict)}
    for c in cast or []:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        if c["id"] in have:
            board["cast"][have[c["id"]]] = c
        else:
            board.setdefault("cast", []).append(c)


def redo_pass(engine, job: Path, title: str, style: str, cfg: dict, catalog: dict, sents: list, flagged: dict) -> dict:
    """re-direct the flagged shots (flagged = {id: {codes, note, fix}}) inside their moments — batches of <= 8 shots per
    Opus call, 3 calls at once — preview every change (one more try on its own preview frames), final-render the
    changed shots, repair-check them, re-join the affected clips, relock."""
    root = job / "threed"
    rdir = root / "redo" / time.strftime("%m%d_%H%M%S")
    rdir.mkdir(parents=True, exist_ok=True)
    board = json.loads((root / "board_final.json").read_text(encoding="utf-8"))
    mp4 = _final_map(job, board)
    before_board = copy.deepcopy(board)
    lang = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("language") or "English"
    notes = _notes_of(job)
    lk = SB.look_text(cfg.get("preset"), "review") if hasattr(SB, "look_text") else ""
    if lk:
        notes = lk + "\n" + (notes or "")          # the redo keeps the look (it is intentional, never "fixed" to realism)
    all_ids = {sc["id"] for sc in _all_scenes(board)}
    flagged = {k: v for k, v in flagged.items() if k in all_ids}
    if not flagged:
        raise RuntimeError("none of those shots is in the finished board")
    mids = [m["id"] for m in board["moments"] if any(sc["id"] in flagged for sc in m["scenes"])]
    _say(engine, f"redo — {len(flagged)} shot(s) in {len(mids)} moment(s): {', '.join(sorted(flagged)[:12])}"
                 + (" ..." if len(flagged) > 12 else ""))
    words = _scene_words(board, sents)
    # the frames the QA saw (or fresh ones) -> the director SEES what went wrong
    rows = _qa_rows(job, board, mp4, sents, set(flagged), fdir=rdir / "before")
    for r in rows:
        flagged[r["id"]].setdefault("frames", r["frames"])
    t_start = time.time()
    problems, changed_all, prev_rows = {}, set(), []
    for attempt in (1, 2):
        ask_ids = set(flagged) if attempt == 1 else set(problems)
        if not ask_ids:
            break
        rows_now = [r for r in rows if r["id"] in ask_ids] if attempt == 1 else prev_rows
        batches = _redo_batches(board, ask_ids)
        chk = SB.board_checks(board, catalog=catalog)
        snap = copy.deepcopy(board)

        def one(bk, attempt=attempt, ask_ids=ask_ids, rows_now=rows_now, batches=batches, chk=chk, snap=snap):
            mids_b = batches[bk]
            part = {"throughline": snap.get("throughline", ""), "cast": snap.get("cast", []),
                    "money_shots": snap.get("money_shots", []), "moments": [m for m in snap["moments"] if m["id"] in mids_b]}
            for k_ in ("look", "treatment", "newsreels"):   # FILM 1: a film board stays a film board in the redo (FILM 2: + its FILMS)
                if snap.get(k_):
                    part[k_] = snap[k_]
            ids_b = {sc["id"] for m in part["moments"] for sc in m["scenes"] if sc["id"] in ask_ids}
            paths, legend = qa_sheets([r for r in rows_now if r["id"] in ids_b], rdir / f"a{attempt}_b{bk + 1}_sheet")
            prompt = _redo_prompt(title, part, {k: flagged.get(k, {"codes": [], "note": ""}) for k in ids_b}, words, legend,
                                  chk, catalog, lang, notes, attempt, problems, look=cfg.get("preset"))
            (rdir / f"a{attempt}_b{bk + 1}_prompt.txt").write_text(prompt, encoding="utf-8")
            raw = _look(engine, prompt, paths, cfg["model"], SB.REVIEW_TOKENS)
            try:
                reply = SB._json_object(raw)
            except (ValueError, json.JSONDecodeError):
                raw = _look(engine, prompt + "\n\nYour previous reply was not valid JSON. Output ONLY the JSON object.", paths,
                            cfg["model"], SB.REVIEW_TOKENS)
                reply = SB._json_object(raw)
            (rdir / f"a{attempt}_b{bk + 1}_reply.json").write_text(json.dumps(reply, indent=1, ensure_ascii=False), encoding="utf-8")
            return part, reply, ids_b

        def safe(bk):
            try:
                return one(bk)
            except (Exception, SystemExit) as e:                    # noqa: BLE001 - those shots keep their clips
                _say(engine, f"redo call {bk + 1} failed — {type(e).__name__}: {str(e)[:120]}")
                return None
        _say(engine, f"redo {attempt}/2 — Claude re-directs {len(ask_ids)} shot(s) in {len(batches)} call(s) with the QA "
                     f"notes and their frames...")
        with ThreadPoolExecutor(max_workers=min(3, len(batches))) as ex:
            got = list(ex.map(safe, range(len(batches))))
        was = {sc["id"]: sc for sc in _all_scenes(board)}
        for res in got:
            if not res:
                continue
            part, reply, ids_b = res
            # only the asked shots change, or the moments the director restructured whole
            reply = dict(reply, scenes=[x for x in reply.get("scenes") or [] if isinstance(x, dict) and str(x.get("id")) in ids_b])
            new, _n, _v, _sc, _t = SB.apply_review(part, reply, catalog, log=lambda x: engine.log(x.strip()), flagged=ids_b,
                                                   last_round=False, restructure_ok={m["id"] for m in part["moments"]})
            by = {m["id"]: m for m in new["moments"]}
            # a moment that was not re-cut changes only in the asked shots (the review's autofixes on its other shots
            # would re-render them and leave the board and their clips apart)
            olds_m = {m["id"]: m for m in part["moments"]}
            for mid_, nm in by.items():
                om = olds_m.get(mid_)
                if om and [x["id"] for x in nm["scenes"]] == [x["id"] for x in om["scenes"]]:
                    olds = {x["id"]: x for x in om["scenes"]}
                    nm["scenes"] = [x if x["id"] in ids_b else copy.deepcopy(olds[x["id"]]) for x in nm["scenes"]]
            board["moments"] = [by.get(m["id"], m) for m in board["moments"]]
            _merge_cast(board, new.get("cast"))
            for n in [str(x) for x in reply.get("notes") or []][:8]:
                engine.log(f"  3D redo: {n[:160]}")
        now = {sc["id"]: sc for sc in _all_scenes(board)}
        changed = {sid for sid, sc in now.items() if sid not in was or json.dumps(sc, sort_keys=True) != json.dumps(was[sid], sort_keys=True)}
        if not changed:
            _say(engine, f"redo {attempt}/2 — the director changed nothing")
            break
        changed_all |= changed
        mids = sorted(set(mids) | {m["id"] for m in board["moments"] if any(sc["id"] in changed for sc in m["scenes"])},
                      key=lambda x: [m["id"] for m in board["moments"]].index(x))
        # preview the changed shots (3 stills each): black / empty / the engine's hard codes / the spec hard fails
        pdir = rdir / f"p{attempt}"
        sub = {"cast": board.get("cast", []), "moments": [{"id": 0, "scenes": [now[x] for x in sorted(changed_all) if x in now]}]}
        try:
            rep = _render(engine, _video(sub, preset=cfg.get("preset")), pdir, ["--preview-frac", REPAIR_FRACS, "--w", str(cfg["preview_w"]), "--h",
                                                     str(cfg["preview_h"]), "--quality", "draft"], f"redo previews {attempt}")
        except Exception as e:                                     # noqa: BLE001
            _say(engine, f"redo previews failed — {str(e)[:160]}; rendering the fixes unchecked")
            break
        problems = _redo_verdict(rep, board, catalog, set(changed_all) & set(now))
        stills = {str(x.get("id")): x.get("stills") or [] for x in rep.get("scenes") or []}
        prev_rows = [{"id": sid, "t0": 0, "dur": now[sid]["dur"], "words": words.get(sid, ""), "shows": "",
                      "frames": [st["file"] for st in stills.get(sid, [])][:3], "hint": "; ".join(problems[sid])[:120]}
                     for sid in problems if sid in now]
        _say(engine, f"redo {attempt}/2 — previews: {len(changed_all) - len(problems)} of {len(changed_all)} changed shot(s) "
                     f"read" + (f"; still failing: {', '.join(f'{k} ({v[0][:60]})' for k, v in list(problems.items())[:4])}"
                                if problems else ""))
        for sid in problems:                                        # the retry looks at its own fix
            flagged.setdefault(sid, {"codes": ["wrong"], "note": "a new shot of the restructured moment"})
        if not problems:
            break
    # still failing after the last try (black, empty, a camera the engine cannot fly, a hard spec fail): no render is
    # spent on it — the shot keeps its old clip (a re-cut moment goes back whole) and is reported for another redo
    kept_old = []
    if problems:
        old_m = {m["id"]: m for m in before_board["moments"]}
        for i, m in enumerate(board["moments"]):
            bad = [sc["id"] for sc in m["scenes"] if sc["id"] in problems]
            if not bad or m["id"] not in old_m:
                continue
            old_ids = [sc["id"] for sc in old_m[m["id"]]["scenes"]]
            if [sc["id"] for sc in m["scenes"]] != old_ids:
                board["moments"][i] = copy.deepcopy(old_m[m["id"]])
                kept_old += [f"moment {m['id']} (re-cut; {', '.join(bad)} still failing)"]
                changed_all -= {sc["id"] for sc in m["scenes"]}
            else:
                olds = {sc["id"]: sc for sc in old_m[m["id"]]["scenes"]}
                m["scenes"] = [copy.deepcopy(olds[sc["id"]]) if sc["id"] in problems else sc for sc in m["scenes"]]
                kept_old += bad
                changed_all -= set(bad)
        if kept_old:
            _say(engine, f"redo — still failing after 2 tries, the old clip stays: {', '.join(kept_old)} (see redo.json; "
                         f"redo them again with --note, or look at them by hand)")
    if not changed_all:
        return {"changed": [], "moments": mids, "kept_old": kept_old, "problems_left": problems,
                "seconds": round(time.time() - t_start, 1)}
    # the final render of every changed shot; the old clips are kept in final/_before_redo
    now = {sc["id"]: sc for sc in _all_scenes(board)}
    fx = [now[x] for x in sorted(changed_all) if x in now]
    fdir = rdir / "final"
    _say(engine, f"redo — rendering {len(fx)} shot(s) at 1920x1080, {cfg['sub']} sub-frames")
    rep = _render(engine, _video({"cast": board.get("cast", []), "moments": [{"id": 0, "scenes": fx}]}, cfg["sub"], preset=cfg.get("preset")), fdir,
                  ["--quality", "final", "--force"], "redo final render", len(fx),
                  lambda k: _say(engine, f"redo — rendered {k}/{len(fx)}"))
    keep = root / "final" / "_before_redo"
    keep.mkdir(parents=True, exist_ok=True)
    got = []
    for sc in rep.get("scenes") or []:
        sid = str(sc.get("id"))
        if sc.get("mp4") and Path(sc["mp4"]).exists():
            dst = root / "final" / f"{sid}.mp4"
            if dst.exists() and not (keep / f"{sid}.mp4").exists():
                shutil.copy2(dst, keep / f"{sid}.mp4")
            shutil.copy2(sc["mp4"], dst)
            mp4[sid] = str(dst)
            got.append(sid)
    lost = [sc["id"] for sc in fx if sc["id"] not in got]
    if lost:                                                        # not rendered: those moments go back as they were
        _say(engine, f"redo — {len(lost)} shot(s) did not render ({', '.join(lost[:5])}); their moments keep the old version")
        bad_m = {m["id"] for m in board["moments"] if any(sc["id"] in lost for sc in m["scenes"])}
        old_m = {m["id"]: m for m in before_board["moments"]}
        board["moments"] = [old_m[m["id"]] if m["id"] in bad_m else m for m in board["moments"]]
        mp4 = {**_final_map(job, before_board), **{k: v for k, v in mp4.items() if k not in lost}}
    # the repair check on the new clips (nothing black ships)
    rs = {}
    try:
        board, mp4, rs = repair_pass(engine, job, board, mp4, cfg, catalog, sents, title, style, only=set(got))
    except (Exception, SystemExit) as e:                           # noqa: BLE001
        rs = {"error": str(e)[:200]}
        _say(engine, f"redo repair check skipped — {str(e)[:160]}")
    # the board files follow; the clips of the touched moments are re-joined, the lock rewritten (its timeline kept)
    before_clips = {}
    for m in board["moments"]:
        if m["id"] in mids:
            c = root / f"threed_{int(m['id']):02d}.mp4"
            if c.exists():
                b = rdir / "before_clips" / c.name
                b.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(c, b)
                before_clips[m["id"]] = str(b)
    _save_board(job, board, mp4, cfg)
    added = relock(engine, job, board, mp4)
    rep_out = {"when": time.strftime("%Y-%m-%d %H:%M:%S"), "asked": sorted(flagged), "moments": mids, "changed": sorted(changed_all),
               "rendered": got, "lost": lost, "problems_left": problems, "kept_old": kept_old,
               "repair": {k: v for k, v in (rs or {}).items() if k in ("flagged", "fixed", "rescued", "unfixed", "fixes", "error")},
               "before_clips": before_clips, "dir": str(rdir), "clips": len(added), "seconds": round(time.time() - t_start, 1)}
    rep_out["compare"] = _before_after(job, board, before_board, mids, before_clips, rdir, flagged)
    (rdir / "redo.json").write_text(json.dumps(rep_out, indent=1, ensure_ascii=False), encoding="utf-8")
    (root / "redo_last.json").write_text(json.dumps(rep_out, indent=1, ensure_ascii=False), encoding="utf-8")
    return rep_out


def _save_board(job: Path, board: dict, mp4: dict, cfg: dict) -> None:
    """board_final.json, the final render stamp and the cached review follow a changed board (so a later run with the
    lock deleted finds everything consistent)"""
    root = job / "threed"
    (root / "board_final.json").write_text(json.dumps(board, indent=1, ensure_ascii=False), encoding="utf-8")
    key = hashlib.sha1(json.dumps([_video(board, cfg["sub"], preset=cfg.get("preset"))], sort_keys=True).encode()).hexdigest()[:12]
    (root / "final" / "stamp.json").write_text(json.dumps({"key": key, "mp4": mp4}, indent=1), encoding="utf-8")
    try:
        rf = root / "board_reviewed.json"
        if rf.exists():
            got = json.loads(rf.read_text(encoding="utf-8"))
            got["board"] = board
            rf.write_text(json.dumps(got, indent=1, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError):
        pass


def _before_after(job: Path, board: dict, before: dict, mids: list, before_clips: dict, rdir: Path, flagged: dict) -> list:
    """frames of each flagged shot's time in its moment clip, before and after (the clip the viewer sees)"""
    out = []
    old_t = {}
    for m in before["moments"]:
        t = float(m["t0"])
        for sc in m["scenes"]:
            old_t[sc["id"]] = (m["id"], t - float(m["t0"]), float(sc["dur"]))
            t += float(sc["dur"])
    for sid in sorted(flagged):
        if sid not in old_t:
            continue
        mid, off, dur = old_t[sid]
        new_clip = job / "threed" / f"threed_{int(mid):02d}.mp4"
        old_clip = before_clips.get(mid)
        row = {"id": sid, "moment": mid, "at": round(off + dur / 2, 2), "before": "", "after": ""}
        for tag, clip in (("before", old_clip), ("after", str(new_clip))):
            if clip and Path(clip).exists():
                pth = rdir / "compare" / f"{sid}_{tag}.jpg"
                if _grab(clip, off + dur * 0.5, pth, 960, 540):
                    row[tag] = str(pth)
        out.append(row)
    try:
        from PIL import Image, ImageDraw
        rows = [r for r in out if r["before"] and r["after"]]
        if rows:
            W, H = 960, 540
            sheet = Image.new("RGB", (2 * W + 30, len(rows) * (H + 40) + 10), (16, 16, 16))
            d = ImageDraw.Draw(sheet)
            for i, r in enumerate(rows):
                y = 10 + i * (H + 40)
                d.text((10, y), f"{r['id']}  (moment {r['moment']}, {r['at']:.1f} s in)   BEFORE | AFTER", fill=(240, 226, 190))
                sheet.paste(Image.open(r["before"]).convert("RGB"), (10, y + 26))
                sheet.paste(Image.open(r["after"]).convert("RGB"), (20 + W, y + 26))
            sheet.save(rdir / "compare" / "before_after.jpg", quality=85)
    except (OSError, ValueError):
        pass
    return out


# ── command line ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _check() -> int:
    """the engine loads on this computer's GPU: writes the catalog to a temp file and reads the WebGL renderer"""
    import tempfile
    out = Path(tempfile.gettempdir()) / "frontier3d_catalog_check.json"
    r = subprocess.run([sys.executable, str(RENDER), "--catalog", str(out)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", cwd=str(ROOT))
    print((r.stdout or "").strip()[-400:] or (r.stderr or "").strip()[-400:])
    ok = r.returncode == 0 and out.exists()
    out.unlink(missing_ok=True)
    print("Frontier 3D: ready" if ok else "Frontier 3D: the engine did not load (see above)")
    return 0 if ok else 1


def _run(job: Path, until: str = "final") -> int:
    import make_video as mv
    import styles
    styles.load_all()
    try:
        import motion
        styles.apply_to_engine(mv, motion)
    except Exception:                                              # noqa: BLE001
        styles.apply_to_engine(mv, None)
    style = (job / "style.txt").read_text(encoding="utf-8").strip() if (job / "style.txt").exists() else "3d"
    mv._FEATURES["threed"] = True
    segs = []
    sf = job / "threed" / "segs.json"                              # the other scenes' seconds: [[t0, path, dur], ...]
    if until == "review" and sf.exists():
        try:
            segs = [(float(a), str(p), float(d)) for a, p, d in json.loads(sf.read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            segs = []
    out = add_to_timeline(segs, job / "subs.srt", job, style, "--force" in sys.argv, engine=mv, until=until)
    print(json.dumps(out, indent=1))
    return 0


def _lock_cli(job: Path) -> int:
    """python threed.py lock "<job>": re-join every moment from threed/final (after a repair) and write the lock"""
    import make_video as mv
    board = json.loads((job / "threed" / "board_final.json").read_text(encoding="utf-8"))
    st = json.loads((job / "threed" / "final" / "stamp.json").read_text(encoding="utf-8"))
    mp4 = {k: v for k, v in (st.get("mp4") or {}).items() if Path(v).exists()}
    for s in _all_scenes(board):
        f = job / "threed" / "final" / f"{s['id']}.mp4"
        if s["id"] not in mp4 and f.exists():
            mp4[s["id"]] = str(f)
    added = relock(mv, job, board, mp4)
    print(json.dumps({"clips": len(added), "moments": len(board["moments"])}, indent=1))
    return 0


def _repair_cli(job: Path) -> int:
    """python threed.py repair "<job>": the final repair pass on a job whose 3D is already rendered (threed/final)"""
    import make_video as mv
    import styles
    styles.load_all()
    try:
        import motion
        styles.apply_to_engine(mv, motion)
    except Exception:                                              # noqa: BLE001
        styles.apply_to_engine(mv, None)
    style = (job / "style.txt").read_text(encoding="utf-8").strip() if (job / "style.txt").exists() else "3d"
    cfg = _cfg(mv, style)
    catalog = _load_catalog(cfg)
    board = json.loads((job / "threed" / "board_final.json").read_text(encoding="utf-8"))
    st = json.loads((job / "threed" / "final" / "stamp.json").read_text(encoding="utf-8"))
    mp4 = {k: v for k, v in (st.get("mp4") or {}).items() if Path(v).exists()}
    for s in _all_scenes(board):                                   # a clip the stamp lost is still on disk
        f = job / "threed" / "final" / f"{s['id']}.mp4"
        if s["id"] not in mp4 and f.exists():
            mp4[s["id"]] = str(f)
    sents = sentences(mv, job, job / "subs.srt")
    title = ""
    try:
        title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError):
        pass
    _reset_usage()
    t0 = time.time()
    board, mp4, summary = repair_pass(mv, job, board, mp4, cfg, catalog, sents, title, style)
    relock(mv, job, board, mp4)
    el = int(time.time() - t0)
    (job / "threed" / "repair" / "usage.json").write_text(json.dumps(dict(USAGE, seconds=el), indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("after", "notes")}, indent=1))
    print(_usage_line(), f"{el // 60}:{el % 60:02d}")
    return 0


def _cli_setup(job: Path) -> tuple:
    """(make_video, style, cfg, catalog, sentences, title) for a CLI command on a finished job"""
    import make_video as mv
    import styles
    styles.load_all()
    try:
        import motion
        styles.apply_to_engine(mv, motion)
    except Exception:                                              # noqa: BLE001
        styles.apply_to_engine(mv, None)
    style = (job / "style.txt").read_text(encoding="utf-8").strip() if (job / "style.txt").exists() else "3d"
    cfg = _cfg(mv, style)
    catalog = _load_catalog(cfg)
    sents = sentences(mv, job, job / "subs.srt")
    title = ""
    try:
        title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError):
        pass
    return mv, style, cfg, catalog, sents, title


def _opt(args: list, name: str, default=None):
    if name in args:
        i = args.index(name)
        if i + 1 < len(args):
            return args[i + 1]
    return default


def _qa_cli(job: Path, args: list) -> int:
    """python threed.py qa "<job>" [ids...]: the post-render QA of the finished 3D -> threed/qa/qa.json"""
    mv, style, cfg, catalog, sents, title = _cli_setup(job)
    ids = {a for a in args if not a.startswith("--")} or None
    if "--failed" in args:                                          # the shots a failed call left unjudged
        try:
            ids = set(json.loads((job / "threed" / QA_DIR / "qa.json").read_text(encoding="utf-8")).get("failed_calls") or [])
        except (OSError, ValueError):
            ids = set()
        if not ids:
            print("threed qa: no failed shots to look at again")
            return 0
    try:
        with job_lock(job, "threed.py qa"):
            _reset_usage()
            t0 = time.time()
            out = qa_pass(mv, job, title, cfg, sents, ids)
            el = int(time.time() - t0)
            (job / "threed" / QA_DIR / "usage.json").write_text(json.dumps(dict(USAGE, seconds=el), indent=1), encoding="utf-8")
    except JobBusy as e:
        print(f"threed qa: the job is busy — {e}. One job, one runner: try again when it is done.")
        return 2
    print(json.dumps({k: out[k] for k in ("shots", "looked_at", "flagged", "failed_calls", "no_clip")}, indent=1))
    print(_usage_line(), f"{el // 60}:{el % 60:02d}")
    return 0


def _redo_cli(job: Path, args: list) -> int:
    """python threed.py redo "<job>" [ids...] [--from-qa [--min-severity 2]] [--note "what to change"] [--no-verify]:
    the redo, then (unless --no-verify) the QA looks at the shots it rendered and says which are still flagged"""
    ids = [a for a in args if not a.startswith("--") and a not in (_opt(args, "--min-severity"), _opt(args, "--note"))]
    active = _job_active(job)
    if active:
        print(f"threed redo: a Frontier run is working on this job right now ({active} was written moments ago). "
              f"One job, one runner: run redo when it is done.")
        return 2
    mv, style, cfg, catalog, sents, title = _cli_setup(job)
    try:
        with job_lock(job, "threed.py redo"):
            flagged = {}
            qa = {}
            qf = job / "threed" / QA_DIR / "qa.json"
            if qf.exists():
                try:
                    qa = json.loads(qf.read_text(encoding="utf-8")).get("flags") or {}
                except (OSError, ValueError):
                    qa = {}
            if "--from-qa" in args:
                if not qa:
                    print("threed redo: no QA flags — run `threed.py qa` first")
                    return 1
                sev = int(_opt(args, "--min-severity", 2))
                flagged = {k: dict(v) for k, v in qa.items() if int(v.get("severity", 2)) >= sev}
            note = _opt(args, "--note")
            for sid in ids:
                flagged[sid] = dict(qa.get(sid) or {"codes": ["wrong"], "severity": 2, "note": ""})
                if note:
                    flagged[sid]["note"] = (flagged[sid].get("note", "") + " " + note).strip()
            if not flagged:
                print("threed redo: name the shots to redo (ids) or --from-qa")
                return 1
            _reset_usage()
            t0 = time.time()
            res = redo_pass(mv, job, title, style, cfg, catalog, sents, flagged)
            if res.get("rendered") and "--no-verify" not in args:
                # the second look at what was just rendered (a shell of an effect can be "there" and still invisible)
                try:
                    q = qa_pass(mv, job, title, cfg, sents, set(res["rendered"]), log_every=False)
                    left = {k: v for k, v in (q.get("flags") or {}).items() if k in set(res["rendered"])}
                    res["verify"] = {k: f"[{','.join(v['codes'])} s{v['severity']}] {v['note'][:140]}" for k, v in left.items()}
                    print(f"threed redo: the QA looked at the {len(res['rendered'])} new shot(s): "
                          + (f"{len(left)} still flagged — run redo again (--from-qa, or the ids with --note)"
                             if left else "all pass"))
                    for k, v in res["verify"].items():
                        print(f"  {k} {v}")
                except (Exception, SystemExit) as e:               # noqa: BLE001
                    print(f"threed redo: the QA of the new shots failed — {str(e)[:120]}")
            el = int(time.time() - t0)
            res["usage"] = dict(USAGE, seconds=el)
            try:
                Path(res.get("dir", job / "threed")).joinpath("usage.json").write_text(json.dumps(res["usage"], indent=1), encoding="utf-8")
            except OSError:
                pass
    except JobBusy as e:
        print(f"threed redo: the job is busy — {e}. One job, one runner: try again when it is done.")
        return 2
    print(json.dumps({k: v for k, v in res.items() if k not in ("usage", "compare")}, indent=1, ensure_ascii=False)[:4000])
    print(_usage_line(), f"{el // 60}:{el % 60:02d}")
    print("next: run the job in Frontier again (every step cached) — the assembly picks up the re-joined clips")
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "qa":
        sys.exit(_qa_cli(Path(sys.argv[2]), sys.argv[3:]))
    if len(sys.argv) >= 3 and sys.argv[1] == "redo":
        sys.exit(_redo_cli(Path(sys.argv[2]), sys.argv[3:]))
    if len(sys.argv) >= 2 and sys.argv[1] == "check":
        sys.exit(_check())
    if len(sys.argv) >= 3 and sys.argv[1] == "run":
        sys.exit(_run(Path(sys.argv[2])))
    if len(sys.argv) >= 3 and sys.argv[1] == "board":
        sys.exit(_run(Path(sys.argv[2]), until="review"))
    if len(sys.argv) >= 3 and sys.argv[1] in ("repair", "lock"):
        try:
            with job_lock(Path(sys.argv[2]), f"threed.py {sys.argv[1]}"):
                sys.exit((_repair_cli if sys.argv[1] == "repair" else _lock_cli)(Path(sys.argv[2])))
        except JobBusy as e:
            print(f"threed {sys.argv[1]}: the job is busy — {e}")
            sys.exit(2)
    print(__doc__)
