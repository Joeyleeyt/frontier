"""gates/truth.py — the ON-SCREEN TEXT TRUTH GATE (plan time, Robin 2026-10-14: no manual QC).

Every string a module will draw — director labels (overlays.json), docgfx / kit scene fields (motion/doc_scenes.json),
map titles, subtitles and places, photofx / headline texts, 3D board labels and painted names, intro slots, chapter
titles — is checked against the job's own script and research FACTS before anything is rendered:
  1. deterministic rules (truth_judge.det): every number, year, day-month and name must be in the script (or FACTS);
     a quote must be a passage the script/FACTS put in quotation marks; a dateline place, and a map place FACTS do not
     tie to the moment, must be named by the narration right there; a heading the narration says word for word right
     there, a figure it says there, a map place it names there pass at once;
  2. one strict Claude call per ~50 remaining strings (script = cached system prompt; per string: its item, the
     narration around it, the FACTS chunks that match it); every verdict must quote its evidence, and a text that
     drops a qualifier its evidence keeps (outside X, by X's account, reprinted in) fails;
  3. a second look (one call per ~50) at every doubt and at every heading-like text (phrase label, pivot, map caption);
     a doubt acts only when the second look confirms it (a hard rule or a dropped qualifier needs no confirmation);
  4. a failing string is rewritten from the script's own words (kept only if the rewrite passes the hard rules; a
     name, source, speaker, year or date is never re-guessed) or cleared (an optional field) or dropped (a label, a
     quote, a map place, a list element; a container left too thin goes too; a kit part becomes type "none").
Plan files are patched in place (originals in job/truth/before/<time>/), verdicts in job/truth/report.tsv/.json and
cached in job/truth/verdicts.json (a re-plan asks only about new strings; the gate's own rewrites are trusted).
Non-English scripts: what an English reading cannot find (spelled-out figures, inflected names) goes to the judge.
Never raises. Off: FRONTIER_TRUTH_GATE=0 or the style's look.truth = false. Without an answer from Claude only the hard
rules and strong flags act. Hooks: director.plan (end), kits.design (after a fresh design), threed (board, after review).

    /usr/bin/python3 -m gates.truth JOB [--facts F.md ...] [--dry] [--no-claude] [--title T]
"""
import contextlib
import hashlib
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import truth_collect as C
from . import truth_judge as J
from .truth_text import Clock, Corpus

VERSION = "truth-6"
CONFIRM_V = ":c2"            # the second look's cache suffix (bumped when its prompt changes)
BATCH = 50
# S3-09 / F-P12 (night plan 10-23): a kind's batches (the checks, then the second looks) are asked side by side — the
# short-footage redraft's 4 check batches ran one after another (82 s of 133 s, Concorde). The answers are merged into
# the cache in batch order, as one after another would; a pool that cannot run asks them one by one. TRUTH_PAR (read at
# each gate; not a number = unset): unset, 6 on an HTTP lane, at most the lane's places less 3 (Claude Code: 3, with the
# token saver 1 = as before), so the stage's other calls keep places at the door. TRUTH_PAR=1: one after another.
_DEFER = threading.local()


def _par(engine) -> int:
    raw = str(os.environ.get("TRUTH_PAR") or "").strip()
    if raw:
        try:
            return max(1, int(float(raw)))
        except ValueError:
            pass
    try:
        slots = int(engine._claude_slot_count(engine._claude_lane(getattr(engine, "CLAUDE_PROVIDER", "") or "")))
    except Exception:                            # noqa: BLE001 - a stub / another engine: no door known
        return 6
    return min(6, max(1, slots - 3))


@contextlib.contextmanager
def deferred():
    """S3-09: `with truth.deferred():` — the director's own gate (stage "director") checks nothing inside this thread
    and returns {}; the caller gates the plan it KEEPS afterwards (make_video._replan_for_short_footage: a redraft that
    is then thrown away never pays for its 5 truth calls)."""
    prev = getattr(_DEFER, "on", False)
    _DEFER.on = True
    try:
        yield
    finally:
        _DEFER.on = prev


def enabled(engine, style: str) -> bool:
    if os.environ.get("FRONTIER_TRUTH_GATE", "1").strip() == "0":
        return False
    look = (((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}) if engine else {}
    return look.get("truth", True) is not False


def _read(p: Path) -> str:
    try:
        return Path(p).read_text(encoding="utf-8")
    except OSError:
        return ""


def _h(*xs) -> str:
    return hashlib.sha1(json.dumps(xs, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def _ask(engine, prompt: str, batch: list, script: str, job: Path) -> list:
    sys_text = "THE SCRIPT — the narration of this video, word for word:\n\n" + script.strip() + "\n"
    step = getattr(engine, "claude_step", None)
    named = step("gates.truth", job=job) if isinstance(step, type) else contextlib.nullcontext()
    system = getattr(engine, "claude_system", None)
    want = [r["id"] for r in batch]
    with named:
        if isinstance(system, type):
            with system(sys_text):
                return engine._json_items(prompt, max_tokens=max(4000, 130 * len(batch)), want=want, item_key="id")
        return engine._json_items(sys_text + "\n\n" + prompt, max_tokens=max(4000, 130 * len(batch)), want=want,
                                  item_key="id")


def _case(orig: str, fix: str, script: str = "") -> str:
    """the fix in the original's register: ALL CAPS stays caps; otherwise each word as the script writes it"""
    letters = [c for c in orig if c.isalpha()]
    if letters and all(c.isupper() for c in letters):
        return fix.upper()
    fl = [c for c in fix if c.isalpha()]
    if fl and all(c.isupper() for c in fl) and len(fl) > 3:
        import re as _re
        counts = {}
        for w in _re.findall(r"[^\W_][\w'’.-]*", script):
            counts[w] = counts.get(w, 0) + 1
        forms = {}
        for w, n in sorted(counts.items(), key=lambda x: -x[1]):
            forms.setdefault(w.lower(), w)
        out = _re.sub(r"[^\W_][\w'’.-]*", lambda m: forms.get(m.group(0).lower(), m.group(0) if len(m.group(0)) <= 5
                                                                 else m.group(0).lower()), fix)
        return out[:1].upper() + out[1:] if orig[:1].isupper() else out
    return fix


def _first(r: dict, v, S: Corpus, F: Corpus) -> tuple:
    """pass 1: (bad, reasons) from the deterministic status and the first judge's answer"""
    if v is None:
        bad = r["status"] == "fail" or any(f.startswith("!") for f in r["flags"])
        return bad, r["hard"] + [f.lstrip("!") for f in r["flags"]]
    if v.get("trusted") and r["status"] != "fail":
        return False, []                         # this gate's own rewrite, checked when it was made
    why = r["hard"] + ([v["why"]] if v.get("why") else [])
    if r["status"] == "fail" or not v.get("ok"):
        return True, why
    if not J.supported(v.get("evidence") or "", S, F):
        return True, why + ["no words of the script or FACTS support it"]
    hedge = J.dropped_hedge(r, r["text"], v.get("evidence") or "")
    if hedge:
        near = all(J.hedge_near(r["text"], v.get("evidence") or "", h) for h in hedge.split(", "))
        if near and J.supported(v.get("evidence") or "", S, F):
            r["hedge"] = hedge                   # the script's own sentence keeps a qualifier this text drops: no appeal
        return True, why + [f"drops the script's qualifier: {hedge}"]
    gap = J.uncovered(r, r["text"], v.get("evidence") or "", r.get("local", ""))
    if gap:
        return True, why + ["check the words " + ", ".join(gap[:4]) + " against the script"]
    return False, why


def _decide(r: dict, v, v2, S: Corpus, F: Corpus, script: str = "", FX=None) -> None:
    """r['verdict'] / r['action'] / r['new']: a hard rule fails at once; a judge's doubt fails only when the second
    look (v2) confirms it (or no second look could be had)"""
    r["action"], r["new"] = "keep", None
    if r["status"] == "echo":
        r["verdict"] = "said"
        return
    if r["role"] == "report":
        r["verdict"] = "report:" + ("fail" if r["status"] == "fail" else "flag" if r["flags"] else "ok")
        return
    bad, why = _first(r, v, S, F)
    if not bad and v2 is not None and v2.get("false") and J.headline(r) and not (v or {}).get("trusted"):
        ev2 = str(v2.get("evidence") or "")
        if not (J.supported(ev2, S, F) and J.contains_run(J.tokens(ev2), J.tokens(r["text"]))):
            bad, why = True, why + ["second look: " + ev2[:120]]
    field = next((k for k in reversed(r["sub"]) if isinstance(k, str)), "")
    placey = r["tool"] == "map" and field in ("name", "label")    # a dateline place must be said, never inferred
    tie = placey and J.facts_tie(r, FX)
    strong = r["status"] == "fail" or any(f.startswith("!") and not (tie and ("only in FACTS" in f or "not named" in f))
                                          for f in r["flags"])
    if bad and not strong and ((r["kind"] == "name" and field == "text" and r["tool"] == "label") or tie):
        bad, why = False, why + ["kept: a name said in the script / a place FACTS tie to this moment"]
    if bad and r["status"] != "fail" and v2 is not None and not r.get("hedge"):
        bad = bool(v2.get("false"))
        ev2 = str(v2.get("evidence") or "")
        if bad and J.supported(ev2, S, F) and J.contains_run(J.tokens(ev2), J.tokens(r["text"])) \
                and not J.dropped_hedge(r, r["text"], ev2):
            bad, why = False, why + ["kept: its own evidence says it word for word"]
        why = why + ([f"confirmed: {v2.get('evidence', '')[:120]}"] if bad else [])
    r["why"] = "; ".join(why)
    if v is None and not bad:
        r["verdict"] = "unchecked"
        return
    if not bad:
        r["verdict"], r["why"] = "true", "; ".join(w for w in why if w.startswith("kept"))
        return
    r["verdict"] = "fail"
    fixes = [str((x or {}).get("fix") or "").strip() for x in (v2, v)]
    fix = next((f for f in fixes if f and J.fix_ok(r, f, S, F)), "")
    if fix and r["role"] != "elem" and r["tool"] != "map":
        r["action"], r["new"], r["verdict"] = "set", _case(r["text"], fix, script), "fixed"
    elif r["role"] in ("opt", "blank"):
        r["action"], r["verdict"] = "blank", "cleared"
    elif r["role"] == "elem":
        r["action"], r["verdict"] = "drop_elem", "dropped"
    else:
        r["action"], r["verdict"] = "drop_item", "dropped"


def gate(engine, job, style: str = "", title: str = "", stage: str = "plan", facts=(), use_claude: bool = True,
         dry: bool = False, log=None) -> dict:
    """check + patch the job's plan files; returns the summary (also job/truth/report.json). Never raises."""
    log = log or getattr(engine, "log", None) or print
    if stage == "director" and getattr(_DEFER, "on", False):
        log("  truth gate: waits until the new draft is judged (FRONTIER_FAST_REDRAFT_PRECHECK)")
        return {}
    try:
        return _gate(engine, Path(job), style, title, stage, facts, use_claude, dry, log)
    except Exception as e:                       # noqa: BLE001 - a gate never costs the video
        log(f"  truth gate: skipped — {type(e).__name__}: {str(e)[:160]}")
        return {}


def gate_board(engine, job, board: dict, style: str = "", title: str = "", log=None) -> dict:
    """the 3D storyboard's own on-screen texts (scene labels, paper labels, painted names, clock faces) checked and
    patched in memory, as threed.py renders it (the board is not re-read from disk); returns the board"""
    log = log or getattr(engine, "log", None) or print
    try:
        f = Path(job) / "threed" / "board_director.truth.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"board": board}, ensure_ascii=False), encoding="utf-8")
        rep = _gate(engine, Path(job), style, title, "3d", (), True, False, log,
                    only=(("3d", "threed/board_director.truth.json", "board"),))
        if (rep or {}).get("patched"):
            return json.loads(f.read_text(encoding="utf-8"))["board"]
    except Exception as e:                       # noqa: BLE001 - a gate never costs the 3D
        log(f"  truth gate (3D): skipped — {type(e).__name__}: {str(e)[:160]}")
    return board


def _gate(engine, job: Path, style, title, stage, facts, use_claude, dry, log, only=None) -> dict:
    if engine is not None and not enabled(engine, style):
        return {}
    script = _read(job / "script.txt") or _read(job / "script.pasted")
    if not script.strip():
        log("  truth gate: no script.txt — skipped")
        return {}
    title = title or (_read(job / "title.txt").strip().splitlines() or [""])[0]
    t0 = time.time()
    S = Corpus(script)
    fp = J.facts_files(job, facts)
    FX = J.Facts(fp) if fp else None
    F = FX.corpus if FX else Corpus("")
    clock = Clock(job)
    rows = C.collect(job, clock, only)
    if not rows:
        return {}
    for r in rows:
        r["local"] = clock.between(r["t"] - 15.0, r["t1"] + 6.0)
        if r["tool"] == "map" and r["sub"][-1:] in (("name",), ("label",)):
            r["tie"] = J.facts_tie(r, FX)
        r["status"], r["hard"], r["flags"] = J.det(r, r["text"], S, F, r["local"])
    tdir = job / "truth"
    tdir.mkdir(exist_ok=True)
    cache_f = tdir / "verdicts.json"
    try:
        cache = json.loads(cache_f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    sig = _h(VERSION, S.text, FX.text if FX else "")
    key = lambda r: _h(sig, r["tool"], r["kind"], r["sub"], r["text"], r["local"][:600])
    todo, seen = [], set()
    for r in rows:                               # one question per distinct string-in-context (a ship's name x 6)
        if r["status"] != "echo" and r["role"] != "report" and key(r) not in cache and key(r) not in seen:
            seen.add(key(r))
            todo.append(r)
    asked, failed = 0, 0
    can = use_claude and engine is not None and hasattr(engine, "_json_items")

    def ask_one(make, k, b):
        try:
            return k, b, _ask(engine, make(b, title, FX), b, script, job), None
        except (Exception, SystemExit) as e:      # noqa: BLE001 - that batch keeps the deterministic verdicts
            return k, b, None, e

    def judge(batch_rows, make, kind):
        nonlocal asked, failed
        ks = [(k, batch_rows[k:k + BATCH]) for k in range(0, len(batch_rows), BATCH)]
        answers, par = None, _par(engine)
        if par > 1 and len(ks) > 1:               # S3-09: side by side, merged below in batch order
            try:
                with ThreadPoolExecutor(max_workers=min(par, len(ks)), thread_name_prefix="truth") as ex:
                    answers = list(ex.map(lambda kb: ask_one(make, *kb), ks))
            except Exception as e:                # noqa: BLE001 - one after another then
                log(f"  truth gate: batches asked one by one ({type(e).__name__})")
                answers = None
        for k, b, items, err in (answers if answers is not None else (ask_one(make, k, b) for k, b in ks)):
            if err is not None:
                failed += 1
                log(f"  truth gate: {kind} batch {k // BATCH + 1} not judged — {str(err)[:120]}")
                continue
            asked += 1
            got = {str(x.get("id") or "").strip(): x for x in items or [] if isinstance(x, dict)}
            for r in b:
                x = got.get(r["id"])
                if x is None:
                    continue
                if kind == "check" and "ok" in x:
                    cache[key(r)] = {"ok": x.get("ok") is True or str(x.get("ok")).lower() == "true",
                                     "why": str(x.get("why") or "")[:200], "fix": str(x.get("fix") or "")[:200],
                                     "evidence": str(x.get("evidence") or "")[:400]}
                elif kind == "confirm" and "false" in x:
                    cache[key(r) + CONFIRM_V] = {"false": x.get("false") is True or str(x.get("false")).lower() == "true",
                                            "fix": str(x.get("fix") or "")[:200],
                                            "evidence": str(x.get("evidence") or "")[:400]}
            tmp = cache_f.with_suffix(".tmp")
            tmp.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(cache_f)

    if todo and can:
        log(f"  truth gate: Claude checks {len(todo)} on-screen text(s) against the script"
            + (f" + {len(fp)} FACTS file(s)" if fp else "") + f" ({(len(todo) + BATCH - 1) // BATCH} call(s))")
        judge(todo, J.batch_prompt, "check")
    doubt, seen = [], set()
    for r in rows:
        if r["status"] == "check" and r["role"] != "report" and key(r) in cache and key(r) + CONFIRM_V not in cache \
                and key(r) not in seen and not cache[key(r)].get("trusted"):
            seen.add(key(r))
            bad, why = _first(r, cache[key(r)], S, F)
            if (bad and not r.get("hedge")) or (not bad and J.headline(r)):
                r["ask_note"] = "; ".join(why)[:300] or "a heading: does it say exactly what the narration says?"
                doubt.append(r)
    if doubt and can:
        log(f"  truth gate: a second look at {len(doubt)} flagged text(s)")
        judge(doubt, J.confirm_prompt, "confirm")
    for r in rows:
        _decide(r, cache.get(key(r)), cache.get(key(r) + CONFIRM_V), S, F, script, FX)
        if r["action"] == "set":                 # the rewrite stands on the next plan without a new question
            cache[key(dict(r, text=r["new"]))] = {"ok": True, "trusted": True, "why": "", "fix": "",
                                                  "evidence": r.get("why", "")[:300]}
    if not dry and any(r["action"] == "set" for r in rows):
        tmp = cache_f.with_suffix(".tmp")
        tmp.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(cache_f)
    patched = {} if dry else C.apply(job, rows, tdir / "before" / time.strftime("%m%d-%H%M%S"))
    count = {}
    for r in rows:
        count[r["verdict"]] = count.get(r["verdict"], 0) + 1
    rep = {"stage": stage, "version": VERSION, "texts": len(rows), "verdicts": count, "facts": [str(p) for p in fp],
           "claude_calls": asked, "claude_failed": failed, "patched": patched, "dry": dry,
           "seconds": round(time.time() - t0, 1),
           "changes": [{k: r.get(k) for k in ("id", "t", "tool", "kind", "text", "verdict", "new", "why")}
                       | {"field": ".".join(str(x) for x in r["sub"]), "file": r["file"]}
                       for r in rows if r["verdict"] in ("fixed", "cleared", "dropped", "fail", "report:fail")]}
    tag = "" if only is None else f".{stage}"
    (tdir / f"report{tag}.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    with open(tdir / f"report{tag}.tsv", "w", encoding="utf-8") as f:
        f.write("id\tt\ttool\tfield\ttext\tverdict\tnew\twhy\n")
        for r in rows:
            f.write("\t".join(str(x).replace("\t", " ").replace("\n", " ") for x in (
                r["id"], r["t"], f"{r['tool']}:{r['kind']}", ".".join(str(x) for x in r["sub"]), r["text"],
                r["verdict"], r.get("new") or "", r.get("why") or "")) + "\n")
    log(f"  truth gate ({stage}): {len(rows)} on-screen texts — " + ", ".join(f"{v} {k}" for k, v in sorted(count.items()))
        + (" (dry: nothing patched)" if dry else f"; patched {', '.join(patched) or 'nothing'}"))
    return rep


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="gates.truth")
    ap.add_argument("job")
    ap.add_argument("--facts", nargs="*", default=[])
    ap.add_argument("--title", default="")
    ap.add_argument("--style", default="")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--no-claude", action="store_true")
    a = ap.parse_args(argv)
    engine = None
    if not a.no_claude:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        import make_video as engine          # noqa: E402 - the engine's Claude routes
    rep = gate(engine, Path(a.job), a.style, a.title, "cli", a.facts, not a.no_claude, a.dry)
    print(json.dumps({k: rep.get(k) for k in ("texts", "verdicts", "claude_calls", "claude_failed", "patched")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
