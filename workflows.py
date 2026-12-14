"""workflows.py — blocks that run by themselves (Studio → Workflows, studio/js/pages/workflows.js).

A workflow is a small graph of blocks. A start block ("every day at 08:00 — or as soon as the computer is on after
that") leads to steps: scan a channel for ideas, pick the one title to make today, make the video. Each block gets
what the block before it produced. The routes and the clock are in workflows_api.py; this file is the registry, the
store, the checks and the runner.

Other parts of Frontier add their own blocks and templates:

    import workflows
    workflows.register_node("channel.plan_next", {label, group, icon, description, inputs, outputs, fields}, run)
    workflows.register_template("channel.daily", "Every morning: the next video of my plan", "…", build)

    run(config: dict, inp: dict, ctx: Ctx) -> dict      # in a worker thread of the app; may block for minutes
        config   the block's own settings (cleaned by its `fields`)
        inp      what the block before it returned ({} for a start block)
        ctx.say(line)            a line in the run's log
        ctx.client               a Flask test client of the app: ctx.client.post("/api/run", json=…) reuses its routes
        ctx.stop                 a threading.Event, set when the user presses Stop — check it while waiting
        raise StepError("why")   fails the step in words the page shows
    build() -> {"name", "nodes": [...], "edges": [...]}  # a ready graph for the template

Fields a block declares (the page renders them generically): {key, label, kind, default, hint?, options?, min?, max?}
with kind in text, textarea, number, bool, select, time, days, channel (an Ideation channel), style, language.

The contract between blocks that hand on a video title — any block that produces one, and the "Make the video"
block that consumes it:  {"title", "title_en"?, "language"?, "style"?, "minutes"?, "extra"?, "why"?,
"channel"?, "idea"?, "channel_title"?, "avatar_id"?, "avatar_s"?, "avatar_count"?, "offer"?, "offer_plugs"?,
"thumb_ref"?, "features"?, "character"?}

Data (outside the Frontier folder, like Ideation's):  ~/.frontier/workflows/<id>.json,
~/.frontier/workflows/runs/<run id>.json, ~/.frontier/workflows/fired.json (the day each schedule last fired).
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

ROOT = Path(os.environ.get("FRONTIER_WORKFLOWS_DIR") or (Path.home() / ".frontier" / "workflows"))
RUNS = ROOT / "runs"
FIRE_LOCK = ROOT / ".fire.lock"
GROUP_ORDER = ["Start", "Ideation", "Channels", "Video"]
KINDS = {"text", "textarea", "number", "bool", "select", "time", "days", "channel", "style", "language"}
_ID = re.compile(r"^wf-[a-f0-9]{8}$")
_NODE_ID = re.compile(r"^n[\w-]{1,30}$")
_RUN_ID = re.compile(r"^[\w-]{6,60}$")


class StepError(RuntimeError):
    """A step that cannot go on, worded for the page."""


NODES: dict = {}          # type → {"meta": {...}, "run": fn}
TEMPLATES: dict = {}      # id → {"id", "name", "description", "build"}


def register_node(type_: str, meta: dict, run) -> None:
    fields = []
    for f in meta.get("fields") or []:
        if not isinstance(f, dict) or not f.get("key") or f.get("kind") not in KINDS:
            raise ValueError(f"{type_}: a field needs a key and a kind in {sorted(KINDS)}")
        fields.append(dict(f))
    NODES[type_] = {"meta": {"type": type_, "label": meta.get("label") or type_, "group": meta.get("group") or "More",
                             "icon": meta.get("icon") or "circle", "description": meta.get("description") or "",
                             "inputs": 1 if meta.get("inputs", 1) else 0, "outputs": 1 if meta.get("outputs", 1) else 0,
                             "order": int(meta.get("order", 50)), "fields": fields},
                    "run": run}


def register_template(id_: str, name: str, description: str, build) -> None:
    TEMPLATES[id_] = {"id": id_, "name": name, "description": description, "build": build}


def types() -> list:
    order = {g: i for i, g in enumerate(GROUP_ORDER)}
    return [n["meta"] for n in sorted(NODES.values(), key=lambda n: (order.get(n["meta"]["group"], 99),
                                                                       n["meta"]["group"], n["meta"]["order"],
                                                                       n["meta"]["label"]))]


def templates() -> list:
    return [{k: t[k] for k in ("id", "name", "description")} for t in TEMPLATES.values()]


# ── files ──────────────────────────────────────────────────────────────────────────────────────

def _read(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, obj) -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.tmp-{os.getpid()}-{threading.get_ident()}")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def ok_id(wid: str) -> bool:
    return bool(_ID.match(wid or ""))


def load(wid: str) -> dict:
    return _read(ROOT / f"{wid}.json", None) if ok_id(wid) else None


def all_workflows() -> list:
    out = []
    for f in sorted(ROOT.glob("wf-*.json")):
        w = _read(f, None)
        if isinstance(w, dict) and ok_id(w.get("id", "")):
            out.append(w)
    out.sort(key=lambda w: -float(w.get("created") or 0))
    return out


def save(wf: dict) -> dict:
    wf["updated"] = time.time()
    _write(ROOT / f"{wf['id']}.json", wf)
    return wf


def delete(wid: str) -> bool:
    try:
        (ROOT / f"{wid}.json").unlink()
        return True
    except OSError:
        return False


def create(name: str = "", template: str = "") -> dict:
    wf = {"id": f"wf-{secrets.token_hex(4)}", "name": (name or "").strip()[:80] or "New workflow", "enabled": True,
          "nodes": [], "edges": [], "created": time.time(), "armed": time.time()}
    t = TEMPLATES.get(template or "")
    if t:
        g = t["build"]() or {}
        wf["name"] = (name or "").strip()[:80] or g.get("name") or t["name"]
        wf = clean(wf, {"nodes": g.get("nodes") or [], "edges": g.get("edges") or []})
    return save(wf)


# ── checking what the page sends ───────────────────────────────────────────────────────────────

def clean_config(meta: dict, cfg: dict) -> dict:
    cfg = cfg if isinstance(cfg, dict) else {}
    out = {}
    for f in meta.get("fields") or []:
        k, kind, dv = f["key"], f["kind"], f.get("default")
        v = cfg.get(k, dv)
        try:
            if kind == "bool":
                v = bool(v)
            elif kind == "number":
                v = float(v if v not in (None, "") else (dv or 0))
                lo, hi = f.get("min"), f.get("max")
                v = max(lo, v) if lo is not None else v
                v = min(hi, v) if hi is not None else v
                v = int(v) if float(v).is_integer() else v
            elif kind == "time":
                v = str(v or dv or "08:00")
                if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
                    v = str(dv or "08:00")
            elif kind == "days":
                v = sorted({int(x) for x in (v if isinstance(v, list) else (dv or [])) if str(x).isdigit()
                            and 1 <= int(x) <= 7}) or [1, 2, 3, 4, 5, 6, 7]
            elif kind == "select":
                allowed = [o.get("value") for o in f.get("options") or []]
                v = v if v in allowed else (dv if dv in allowed else (allowed[0] if allowed else ""))
            elif kind == "textarea":
                v = str(v or "")[:4000]
            else:                                   # text, channel, style, language
                v = str(v or "")[:300]
        except (TypeError, ValueError):
            v = dv
        out[k] = v
    return out


def clean(wf: dict, d: dict) -> dict:
    """The workflow with the page's changes, checked: known blocks, real links, one link into each block, no loops.
    Raises ValueError with the reason."""
    wf = dict(wf)
    before = json.dumps([(n["id"], n["config"]) for n in _schedules(wf)], sort_keys=True)
    was_on = bool(wf.get("enabled"))
    if "name" in d:
        wf["name"] = str(d.get("name") or "").strip()[:80] or "Untitled workflow"
    if "enabled" in d:
        wf["enabled"] = bool(d.get("enabled"))
    if "nodes" in d:
        nodes, seen = [], set()
        for n in d.get("nodes") or []:
            if not isinstance(n, dict):
                continue
            nid, typ = str(n.get("id") or ""), str(n.get("type") or "")
            if not _NODE_ID.match(nid) or nid in seen:
                raise ValueError(f"a block has a bad or repeated id ({nid!r})")
            if typ not in NODES:
                raise ValueError(f"unknown block “{typ}” — it may belong to a part of Frontier that is not installed")
            seen.add(nid)
            try:
                x, y = float(n.get("x") or 0), float(n.get("y") or 0)
            except (TypeError, ValueError):
                x, y = 0.0, 0.0
            nodes.append({"id": nid, "type": typ, "x": round(max(-5000, min(20000, x))),
                          "y": round(max(-5000, min(20000, y))),
                          "config": clean_config(NODES[typ]["meta"], n.get("config"))})
        wf["nodes"] = nodes
    if "edges" in d or "nodes" in d:
        by = {n["id"]: n for n in wf.get("nodes") or []}
        edges, seen, into = [], set(), set()
        for e in (d.get("edges") if "edges" in d else wf.get("edges")) or []:
            if not isinstance(e, dict):
                continue
            a, b = str(e.get("from") or ""), str(e.get("to") or "")
            if a not in by or b not in by:
                if "edges" in d:
                    raise ValueError("a link points at a block that is not there")
                continue                             # the block it pointed at was deleted
            if a == b or (a, b) in seen:
                continue
            sent = "edges" in d                      # links the page sent are checked; old ones that no longer fit go
            if not NODES[by[a]["type"]]["meta"]["outputs"] or not NODES[by[b]["type"]]["meta"]["inputs"]:
                if not sent:
                    continue
                raise ValueError("a link must run from a block's right dot to the next block's left dot")
            if b in into:
                if not sent:
                    continue
                raise ValueError("a block can be reached by one link only")
            seen.add((a, b))
            into.add(b)
            edges.append({"from": a, "to": b})
        _no_cycle(edges)
        wf["edges"] = edges
    after = json.dumps([(n["id"], n["config"]) for n in _schedules(wf)], sort_keys=True)
    if (wf.get("enabled") and not was_on) or after != before:
        wf["armed"] = time.time()        # a schedule counts from now: a day already past its time is not "missed"
    return wf


def _no_cycle(edges: list) -> None:
    nxt = {}
    for e in edges:
        nxt.setdefault(e["from"], []).append(e["to"])
    state = {}

    def visit(n):
        if state.get(n) == 1:
            raise ValueError("these links make a loop — a workflow has to end somewhere")
        if state.get(n) == 2:
            return
        state[n] = 1
        for m in nxt.get(n, []):
            visit(m)
        state[n] = 2
    for n in list(nxt):
        visit(n)


# ── the schedule ───────────────────────────────────────────────────────────────────────────────

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _schedules(wf: dict) -> list:
    return [n for n in wf.get("nodes") or [] if n["type"] == "trigger.schedule"]


def _days_text(days: list) -> str:
    days = sorted(days or [])
    if days == [1, 2, 3, 4, 5, 6, 7]:
        return "Every day"
    if days == [1, 2, 3, 4, 5]:
        return "Mon–Fri"
    if days == [6, 7]:
        return "Weekends"
    return ", ".join(DAY_NAMES[d - 1] for d in days)


def schedule_text(wf: dict) -> str:
    s = _schedules(wf)
    if not s:
        return ""
    c = s[0]["config"]
    return f"{_days_text(c.get('days'))} at {c.get('time') or '08:00'}"


def _fired() -> dict:
    return _read(ROOT / "fired.json", {}) or {}


def next_text(wf: dict, now: _dt.datetime = None) -> str:
    s = _schedules(wf)
    if not s or not wf.get("enabled"):
        return ""
    now = now or _dt.datetime.now()
    c = s[0]["config"]
    hh, mm = (int(x) for x in (c.get("time") or "08:00").split(":"))
    fired = (_fired().get(wf["id"]) or {}).get(s[0]["id"]) or ""
    for add in range(8):
        day = now.date() + _dt.timedelta(days=add)
        if day.isoweekday() not in (c.get("days") or [1, 2, 3, 4, 5, 6, 7]):
            continue
        when = _dt.datetime.combine(day, _dt.time(hh, mm))
        if add == 0 and (fired == day.isoformat() or float(wf.get("armed") or wf.get("created") or 0) > when.timestamp()):
            continue
        if add == 0 and now >= when:
            return "As soon as it can — today" if c.get("catch_up", True) and fired != day.isoformat() else ""
        label = "Today" if add == 0 else "Tomorrow" if add == 1 else DAY_NAMES[day.isoweekday() - 1]
        return f"{label} at {c.get('time') or '08:00'}"
    return ""


def due(wf: dict, now: _dt.datetime = None) -> list:
    """The start blocks of this workflow that should fire now: enabled, today is one of their days, it is their time
    or later (later only with catch_up — 'the computer was off at 08:00'), and they have not fired today."""
    if not wf.get("enabled"):
        return []
    now = now or _dt.datetime.now()
    fired = _fired().get(wf["id"]) or {}
    out = []
    for n in _schedules(wf):
        c = n["config"]
        if now.isoweekday() not in (c.get("days") or [1, 2, 3, 4, 5, 6, 7]):
            continue
        if fired.get(n["id"]) == now.date().isoformat():
            continue
        hh, mm = (int(x) for x in (c.get("time") or "08:00").split(":"))
        when = _dt.datetime.combine(now.date(), _dt.time(hh, mm))
        if now < when or (not c.get("catch_up", True) and now - when > _dt.timedelta(minutes=30)):
            continue
        if float(wf.get("armed") or wf.get("created") or 0) > when.timestamp():
            continue                     # made, switched on or re-timed after today's time: it starts next time
        out.append(n["id"])
    return out


class _FileLock:
    """Every Frontier on this computer shares one clock: a start block fires once, whoever sees it first."""

    def __enter__(self):
        ROOT.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        while True:
            try:
                fd = os.open(str(FIRE_LOCK), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, json.dumps({"pid": os.getpid(), "at": time.time()}).encode())
                os.close(fd)
                return self
            except FileExistsError:
                held = _read(FIRE_LOCK, {}) or {}
                if time.time() - float(held.get("at") or 0) > 60:
                    try:
                        FIRE_LOCK.unlink()
                    except OSError:
                        pass
                    continue
                if time.time() - t0 > 20:
                    raise TimeoutError("the workflow clock is busy")
                time.sleep(0.2)

    def __exit__(self, *a):
        try:
            FIRE_LOCK.unlink()
        except OSError:
            pass


def claim(wf: dict, node_ids: list, day: str) -> list:
    """Mark these start blocks as fired today; → the ones this process won (another Frontier may have been first)."""
    with _FileLock():
        fired = _fired()
        mine = fired.setdefault(wf["id"], {})
        won = [n for n in node_ids if mine.get(n) != day]
        for n in won:
            mine[n] = day
        if won:
            _write(ROOT / "fired.json", fired)
    return won


def unclaim(wf: dict, node_ids: list, day: str) -> None:
    """Give a day back: the start blocks did not really start, so the next tick (or another Frontier) may run them."""
    with _FileLock():
        fired = _fired()
        mine = fired.get(wf["id"]) or {}
        changed = False
        for n in node_ids:
            if mine.get(n) == day:
                mine.pop(n, None)
                changed = True
        if changed:
            if mine:
                fired[wf["id"]] = mine
            else:
                fired.pop(wf["id"], None)
            _write(ROOT / "fired.json", fired)


def record_failure(wf: dict, trigger: str, error: str) -> dict:
    """A run that never got going, kept like any other so the page shows why (the clock has no window of its own)."""
    run = {"id": f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}", "workflow": wf["id"],
           "name": wf.get("name"), "trigger": trigger, "state": "error", "started": time.time(),
           "finished": time.time(), "error": str(error)[:400], "pid": os.getpid(), "steps": []}
    save_run(run)
    return run


# ── running ────────────────────────────────────────────────────────────────────────────────────

class Ctx:
    def __init__(self, run: dict, client=None):
        self.run, self.client, self.stop = run, client, threading.Event()

    def say(self, line: str) -> None:
        log = self.run.setdefault("log", [])
        log.append(f"{time.strftime('%H:%M:%S')} {line}"[:400])
        del log[:-200]
        save_run(self.run)


_ACTIVE: dict = {}        # run id → Ctx (runs started by this process)


def save_run(run: dict) -> None:
    run["updated"] = time.time()
    _write(RUNS / f"{run['id']}.json", run)


def load_run(rid: str):
    return _read(RUNS / f"{rid}.json", None) if _RUN_ID.match(rid or "") else None


def runs(wid: str = "", limit: int = 20) -> list:
    out = []
    if not RUNS.is_dir():
        return out
    for f in sorted(RUNS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        r = _read(f, None)
        if not isinstance(r, dict) or (wid and r.get("workflow") != wid):
            continue
        if r.get("state") == "running" and r.get("id") not in _ACTIVE and r.get("pid") != os.getpid():
            from ideation import pid_alive                          # a run of a Frontier that is gone
            if not pid_alive(r.get("pid")) and time.time() - float(r.get("updated") or 0) > 120:
                r = {**r, "state": "error", "error": "Frontier stopped while this was running — press Run now"}
        out.append(r)
        if len(out) >= limit:
            break
    return out


def running(wid: str) -> dict:
    return next((r for r in runs(wid, limit=5) if r.get("state") == "running"), None)


def _order(wf: dict, starts: list) -> list:
    """The blocks reachable from these starts, each after the block that leads to it."""
    nxt = {}
    for e in wf.get("edges") or []:
        nxt.setdefault(e["from"], []).append(e["to"])
    order, seen, queue = [], set(), list(starts)
    while queue:
        n = queue.pop(0)
        if n in seen:
            continue
        seen.add(n)
        order.append(n)
        queue += nxt.get(n, [])
    return order


def start(wf: dict, trigger: str, starts: list = None, client=None) -> dict:
    """Begin a run in a thread of this process and return it at once."""
    by = {n["id"]: n for n in wf.get("nodes") or []}
    if starts is None:
        # by hand: every block nothing leads to is a start (a schedule block included)
        into = {e["to"] for e in wf.get("edges") or []}
        starts = [n["id"] for n in wf.get("nodes") or [] if n["id"] not in into]
    order = _order(wf, starts)
    if not order:
        raise StepError("There is nothing to run — add a block.")
    run = {"id": f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}", "workflow": wf["id"],
           "name": wf.get("name"), "trigger": trigger, "state": "running", "started": time.time(), "finished": None,
           "error": "", "pid": os.getpid(),
           "steps": [{"node": nid, "type": by[nid]["type"], "label": NODES[by[nid]["type"]]["meta"]["label"],
                      "state": "waiting", "started": None, "finished": None, "note": "", "error": "", "output": {}}
                     for nid in order]}
    save_run(run)
    ctx = Ctx(run, client)
    _ACTIVE[run["id"]] = ctx
    threading.Thread(target=_execute, args=(wf, run, ctx), daemon=True, name=f"workflow-{run['id']}").start()
    return run


def stop(rid: str) -> dict:
    ctx = _ACTIVE.get(rid)
    if ctx is not None:
        ctx.stop.set()
        ctx.say("stopping…")
        return ctx.run
    r = load_run(rid)
    if r and r.get("state") == "running":
        r.update(state="stopped", finished=time.time(), error="stopped")
        save_run(r)
    return r


def _execute(wf: dict, run: dict, ctx: Ctx) -> None:
    by = {n["id"]: n for n in wf.get("nodes") or []}
    prev = {e["to"]: e["from"] for e in wf.get("edges") or []}
    out = {}
    steps = {s["node"]: s for s in run["steps"]}
    try:
        for s in run["steps"]:
            nid = s["node"]
            if ctx.stop.is_set():
                s.update(state="skipped", note="stopped")
                continue
            p = prev.get(nid)
            if p and (p not in out):
                s.update(state="skipped", note="the block before it did not finish")
                save_run(run)
                continue
            node = by[nid]
            s.update(state="running", started=time.time())
            save_run(run)
            try:
                res = NODES[node["type"]]["run"](node["config"], dict(out.get(p) or {}) if p else {}, ctx)
                out[nid] = res if isinstance(res, dict) else {}
                s.update(state="done", finished=time.time(), output=_brief(out[nid]),
                         note=str((res or {}).get("note") or "")[:300] if isinstance(res, dict) else "")
            except StepError as ex:
                s.update(state="error", finished=time.time(), error=str(ex)[:400])
            except Exception as ex:                              # noqa: BLE001 - a block's bug fails its step only
                s.update(state="error", finished=time.time(), error=f"{ex.__class__.__name__}: {str(ex)[:300]}")
            save_run(run)
        bad = [s for s in run["steps"] if s["state"] == "error"]
        run.update(state="stopped" if ctx.stop.is_set() else ("error" if bad else "done"), finished=time.time(),
                   error=(bad[0]["error"] if bad else ("stopped" if ctx.stop.is_set() else "")))
    finally:
        save_run(run)
        _ACTIVE.pop(run["id"], None)


def _brief(d: dict) -> dict:
    """What a step hands on, small enough to keep in the run file."""
    out = {}
    for k, v in (d or {}).items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[k] = v[:600] if isinstance(v, str) else v
    return out
