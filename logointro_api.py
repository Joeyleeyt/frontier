"""logointro_api.py — the routes of Studio → Logo intro (the engine is logointro/).

    GET    /api/logointro/variants                 the variants: id, name, Czech name, what it does, what it suits
    GET    /api/logointro/brand?style=             a style's brand kit (look.brand): colours + faces, for the swatch
    GET    /api/logointro/vibe?style=&niche=&titles=   which variants fit the channel's topic and vibe, and why (rules,
                                                   instant; the render's own art direction asks Claude once more)
    GET    /api/logointro/sets                     your intro sets, newest first (status, results, which style uses one)
    POST   /api/logointro/sets                     start one: multipart (logo file) or JSON {name, style, niche, variants[],
                                                   plates: "auto" | "none", logo_b64}; a name alone makes a wordmark
    GET    /api/logointro/sets/<id>                one set: status, progress, results as they come, the log's last lines
    DELETE /api/logointro/sets/<id>                put it aside (moved to ~/.frontier/logointro/aside/, nothing deleted)
    GET    /api/logointro/file/<id>/<name>         an intro (.mp4) or its poster (.jpg)
    GET    /api/logointro/use                      which intro goes in front of which style's / channel's videos
    POST   /api/logointro/use                      {set, variant, style | channel, on}: use it for every video (or stop)

A set renders in a process of its own (python -m logointro make …), one at a time on this computer (a GPU lock), so a
crash or a slow GPU never touches the server; the page polls GET /sets/<id>.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from flask import Blueprint, jsonify, request, send_file

from logointro import VARIANTS, hook

HERE = Path(__file__).resolve().parent
STORE = hook.STORE
SETS = STORE / "sets"
bp = Blueprint("logointro", __name__)
_LOCK = threading.Lock()
_RUNNING: dict = {}
OK_EXT = (".png", ".jpg", ".jpeg", ".webp", ".svg")
MAX_LOGO = 15 << 20


def register(app, **ctx) -> None:
    app.register_blueprint(bp)


def _err(msg: str, code: int = 400):
    return jsonify(error=msg), code


def _sid_ok(sid: str) -> bool:
    return bool(re.fullmatch(r"[0-9]{6}-[0-9]{6}-[a-f0-9]{4}", sid or ""))


def _read(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, obj) -> None:
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)


def _alive(pid) -> bool:
    """A render this server did not start (Frontier restarted meanwhile) still counts while its process lives."""
    try:
        os.kill(int(pid), 0)
        return True
    except (TypeError, ValueError, OSError):
        return False


def _set_view(d: Path) -> dict:
    s = _read(d / "set.json", {}) or {}
    res = _read(d / "out" / "intros.json", []) or []
    use = hook.use_table()
    used = {v.get("file"): k for k, v in use.items() if isinstance(v, dict)}
    out = []
    for r in res:
        name = Path(r.get("mp4") or "").name
        out.append({"variant": r.get("variant"), "dur": r.get("dur"), "file": name,
                    "url": f"/api/logointro/file/{d.name}/{name}",
                    "poster": f"/api/logointro/file/{d.name}/{Path(r.get('poster') or '').name}" if r.get("poster") else "",
                    "used_for": used.get(r.get("mp4"), "")})
    st = s.get("status") or "queued"
    if st == "running" and d.name not in _RUNNING and not _alive(s.get("pid")):
        st = "stopped" if len(out) < len(s.get("variants") or []) else "done"
    log = d / "make.log"
    tail = []
    if log.exists():
        try:
            tail = [ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()][-6:]
        except OSError:
            tail = []
    return {"id": d.name, "name": s.get("name") or "", "style": s.get("style") or "", "niche": s.get("niche") or "",
            "variants": s.get("variants") or [], "status": st, "done": len(out), "results": out,
            "created": s.get("created"), "error": s.get("error") or "", "log": tail[-6:]}


@bp.get("/api/logointro/variants")
def api_variants():
    return jsonify(variants=[dict(id=k, **v) for k, v in VARIANTS.items()])


@bp.get("/api/logointro/brand")
def api_brand():
    from logointro import director
    style = re.sub(r"[^A-Za-z0-9_-]", "", request.args.get("style") or "documentary")[:80] or "documentary"
    return jsonify(brand=director.brand_for_style(style))


@bp.get("/api/logointro/vibe")
def api_vibe():
    from logointro import vibe
    style = re.sub(r"[^A-Za-z0-9_-]", "", request.args.get("style") or "")[:80]
    titles = [t for t in (request.args.get("titles") or "").split("|") if t.strip()][:12]
    r = vibe.rules(vibe.read(style, request.args.get("niche") or "", titles, request.args.get("name") or ""))
    return jsonify(vibe=r)


@bp.get("/api/logointro/sets")
def api_sets():
    rows = []
    if SETS.exists():
        for d in sorted((p for p in SETS.iterdir() if p.is_dir() and _sid_ok(p.name)), reverse=True)[:60]:
            rows.append(_set_view(d))
    return jsonify(sets=rows)


def _runner(sid: str, d: Path, cmd: list) -> None:
    s = _read(d / "set.json", {}) or {}
    try:
        gpurun = Path.home() / "pharos3d" / "gpurun.py"          # Robin's machine-wide GPU lock, when it exists
        full = (["/usr/bin/python3", str(gpurun), f"logointro-{sid}"] + cmd) if gpurun.exists() else cmd
        with _LOCK:                                              # one set renders at a time on this computer
            s["status"] = "running"
            s["started"] = int(time.time())
            _write(d / "set.json", s)
            with open(d / "make.log", "a", encoding="utf-8") as lf:
                p = subprocess.Popen(full, cwd=str(HERE), stdout=lf, stderr=subprocess.STDOUT)
                _RUNNING[sid] = p
                s["pid"] = p.pid
                _write(d / "set.json", s)
                rc = p.wait()
        s = _read(d / "set.json", {}) or s
        s["status"] = "done" if rc == 0 else "error"
        if rc != 0:
            s["error"] = f"the render stopped (exit {rc}) — see the log"
        s["finished"] = int(time.time())
        _write(d / "set.json", s)
    except Exception as e:                                       # noqa: BLE001
        s["status"], s["error"] = "error", str(e)[:300]
        _write(d / "set.json", s)
    finally:
        _RUNNING.pop(sid, None)


@bp.post("/api/logointro/sets")
def api_make():
    form = request.form if request.files else (request.get_json(silent=True) or {})
    name = str(form.get("name") or "").strip()[:80]
    style = re.sub(r"[^A-Za-z0-9_-]", "", str(form.get("style") or "documentary"))[:80] or "documentary"
    niche = str(form.get("niche") or "").strip()[:400]
    raw_v = form.get("variants") or ""
    want = raw_v if isinstance(raw_v, list) else [v for v in str(raw_v).split(",") if v]
    variants = [v for v in want if v in VARIANTS] or list(VARIANTS)
    plates = "none" if str(form.get("plates") or "auto") == "none" else "auto"
    sid = time.strftime("%y%m%d-%H%M%S") + "-" + os.urandom(2).hex()
    d = SETS / sid
    d.mkdir(parents=True, exist_ok=True)
    logo = ""
    f = request.files.get("logo") if request.files else None
    if f and f.filename:
        ext = Path(f.filename).suffix.lower()
        if ext not in OK_EXT:
            shutil.rmtree(d, ignore_errors=True)
            return _err("The logo must be a PNG, JPG, WebP or SVG file.")
        data = f.read(MAX_LOGO + 1)
        if len(data) > MAX_LOGO:
            shutil.rmtree(d, ignore_errors=True)
            return _err("The logo file is larger than 15 MB.")
        (d / f"logo{ext}").write_bytes(data)
        logo = str(d / f"logo{ext}")
    elif form.get("logo_b64"):
        m = re.match(r"data:image/(png|jpeg|jpg|webp|svg\+xml);base64,(.+)$", str(form.get("logo_b64")), re.S)
        if not m:
            shutil.rmtree(d, ignore_errors=True)
            return _err("The logo could not be read.")
        ext = {"jpeg": ".jpg", "svg+xml": ".svg"}.get(m.group(1), "." + m.group(1))
        data = base64.b64decode(m.group(2))[:MAX_LOGO + 1]
        if len(data) > MAX_LOGO:
            shutil.rmtree(d, ignore_errors=True)
            return _err("The logo file is larger than 15 MB.")
        (d / f"logo{ext}").write_bytes(data)
        logo = str(d / f"logo{ext}")
    if not logo and not name:
        shutil.rmtree(d, ignore_errors=True)
        return _err("Add your logo, or type the channel's name.")
    _write(d / "set.json", {"id": sid, "name": name, "style": style, "niche": niche, "variants": variants,
                            "plates": plates, "logo": Path(logo).name if logo else "", "status": "queued",
                            "created": int(time.time())})
    titles = form.get("titles") or ""
    titles = "|".join(titles) if isinstance(titles, list) else str(titles)
    tagline = str(form.get("tagline") or "").strip()[:80]
    cmd = [sys.executable, "-m", "logointro", "make", "--out", str(d / "out"), "--style", style,
           "--variants", ",".join(variants), "--plates", plates, "--vibe"]
    if titles:
        cmd += ["--titles", titles[:1500]]
    if tagline:
        cmd += ["--tagline", tagline]
    if logo:
        cmd += ["--logo", logo]
    if name:
        cmd += ["--name", name]
    if niche:
        cmd += ["--niche", niche]
    threading.Thread(target=_runner, args=(sid, d, cmd), daemon=True).start()
    return jsonify(set=_set_view(d))


@bp.get("/api/logointro/sets/<sid>")
def api_set(sid):
    if not _sid_ok(sid) or not (SETS / sid).is_dir():
        return _err("No such intro set.", 404)
    return jsonify(set=_set_view(SETS / sid))


@bp.delete("/api/logointro/sets/<sid>")
def api_set_aside(sid):
    if not _sid_ok(sid) or not (SETS / sid).is_dir():
        return _err("No such intro set.", 404)
    if sid in _RUNNING:
        return _err("It is still rendering.")
    aside = STORE / "aside"
    aside.mkdir(parents=True, exist_ok=True)
    shutil.move(str(SETS / sid), str(aside / sid))
    return jsonify(ok=True)


@bp.get("/api/logointro/file/<sid>/<name>")
def api_file(sid, name):
    if not _sid_ok(sid) or not re.fullmatch(r"[A-Za-z0-9._-]+\.(mp4|jpg)", name or ""):
        return _err("Not found.", 404)
    p = SETS / sid / "out" / name
    if not p.is_file():
        return _err("Not found.", 404)
    return send_file(str(p), conditional=True, download_name=name)


@bp.get("/api/logointro/use")
def api_use():
    return jsonify(use=hook.use_table())


@bp.post("/api/logointro/use")
def api_set_use():
    d = request.get_json(silent=True) or {}
    sid, variant = str(d.get("set") or ""), str(d.get("variant") or "")
    style = re.sub(r"[^A-Za-z0-9_-]", "", str(d.get("style") or ""))[:80]
    channel = str(d.get("channel") or "").strip()[:200]
    if not style and not channel:
        return _err("Say which style or channel the intro is for.")
    key = f"channel:{channel}" if channel else f"style:{style}"
    if not d.get("on", True):
        return jsonify(use=hook.set_use(key, ""))
    if not _sid_ok(sid) or variant not in VARIANTS:
        return _err("Pick one of your intros.")
    res = _read(SETS / sid / "out" / "intros.json", []) or []
    hit = next((r for r in res if r.get("variant") == variant and Path(r.get("mp4") or "").exists()), None)
    if not hit:
        return _err("That intro is not rendered yet.")
    return jsonify(use=hook.set_use(key, hit["mp4"], variant=variant))
