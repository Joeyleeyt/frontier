"""xedit/vision.py — every XEDIT vision look through one door (R7, Robin 10-16: "make the process as short and cheap
as possible"): the pictures DOWNSCALED (<= 768 px, JPEG q82 — a 1920 px frame is ~4x the tokens and tells a gate
nothing more), the answer CACHED by the prompt + the pictures' bytes (one look per picture set, across runs and
videos: ~/.frontier/xedit_vision.jsonl), and the CHEAPEST model that passes the gate tests (claude-haiku-5-5,
20x under sonnet-5; XEDIT_VISION_MODEL overrides; a reply that is not the JSON asked for is asked once more of the
engine's default model).

    look(engine, prompt, images, kind="xedit.vision", max_tokens=400) -> str (the model's text) or raises
    Engine(engine) — a stand-in engine whose claude_vision goes through look() (handed to shared modules such as
    photofx.source_photos so their picks get the same treatment without editing them)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

CACHE = Path.home() / ".frontier" / "xedit_vision.jsonl"
THUMBS = Path.home() / ".frontier" / "xedit_vision_thumbs"
MAX_SIDE = 768
# R7 measured: claude-haiku-5-5 (20x cheaper) FAILED the gate tests in production (Chernobyl v7: it read a real
# PAGES marker as "the line is not on the page" and the BLUEPRINT accent gold as off-brand) — the engine's own model
# stays the default; the savings come from the 768 px downscale and the cache. XEDIT_VISION_MODEL picks another.
MODEL = os.environ.get("XEDIT_VISION_MODEL", "")
_LOCK = threading.Lock()
_MEM: dict = {}
STATS = {"calls": 0, "cached": 0, "fallback": 0, "images": 0, "bytes_in": 0, "bytes_sent": 0}


def _load() -> None:
    if _MEM or not CACHE.exists():
        return
    try:
        for ln in CACHE.read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(ln)
                _MEM[d["k"]] = d["a"]
            except (ValueError, KeyError):
                continue
    except OSError:
        pass


def small(path, side: int = None) -> Path:
    """A <= side (MAX_SIDE) px JPEG copy (content-hashed name, made once)."""
    side = int(side or MAX_SIDE)
    p = Path(str(path))
    try:
        raw = p.read_bytes()
    except OSError:
        return p
    h = hashlib.sha1(raw).hexdigest()[:20]
    THUMBS.mkdir(parents=True, exist_ok=True)
    out = THUMBS / f"{h}_{side}.jpg"
    if not out.exists():
        try:
            from PIL import Image
            im = Image.open(p)
            im.load()
            if im.mode not in ("RGB", "L"):
                bg = Image.new("RGB", im.size, (128, 128, 128))
                bg.paste(im.convert("RGBA"), mask=im.convert("RGBA").getchannel("A"))
                im = bg
            im = im.convert("RGB")
            w, h_ = im.size
            s = min(1.0, side / float(max(w, h_)))
            if s < 1.0:
                im = im.resize((max(1, int(w * s)), max(1, int(h_ * s))), Image.LANCZOS)
            im.save(out, "JPEG", quality=82)
        except Exception:                                        # noqa: BLE001 - the original then
            return p
    STATS["bytes_in"] += len(raw)
    try:
        STATS["bytes_sent"] += out.stat().st_size
    except OSError:
        pass
    return out


def _key(prompt: str, files: list, model: str) -> str:
    h = hashlib.sha1()
    h.update(model.encode())
    h.update(prompt.encode("utf-8", "ignore"))
    for f in files:
        try:
            h.update(Path(f).read_bytes())
        except OSError:
            h.update(str(f).encode())
    return h.hexdigest()


def _jsonish(txt: str) -> bool:
    return bool(re.search(r"[\[{].*[\]}]", str(txt or ""), re.S))


def look(engine, prompt: str, images: list, kind: str = "xedit.vision", max_tokens: int = 400,
         model: str = None, side: int = None) -> str:
    if engine is None or not hasattr(engine, "claude_vision"):
        raise RuntimeError("no vision in this process")
    model = model or MODEL or getattr(engine, "SCRIPT_MODEL", None) or "claude-sonnet-5"
    # R7: a 150-300 token cap cut answers that explain before their JSON ("stopped at max_tokens (300)" in v7c/v7d:
    # the pick came back without its JSON = "no real picture"); the cap costs nothing unless it is used
    max_tokens = max(int(max_tokens or 0), 800)
    files = [small(p, side) for p in images if p]
    STATS["images"] += len(files)
    k = _key(prompt, files, model)
    with _LOCK:
        _load()
        if k in _MEM:
            STATS["cached"] += 1
            return _MEM[k]
    step = engine.claude_step(kind) if hasattr(engine, "claude_step") else None
    t0 = time.time()

    def ask(m):
        if step is not None:
            with step:
                return engine.claude_vision(prompt, files, model=m, max_tokens=max_tokens)
        return engine.claude_vision(prompt, files, model=m, max_tokens=max_tokens)
    STATS["calls"] += 1
    try:
        txt = ask(model)
    except (Exception, SystemExit):                              # noqa: BLE001 - the engine's default model once
        txt = ""
    if not _jsonish(txt):
        STATS["fallback"] += 1
        txt = ask(getattr(engine, "SCRIPT_MODEL", None) or "claude-sonnet-5")
    with _LOCK:
        _MEM[k] = txt
        try:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            with CACHE.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"k": k, "a": txt, "kind": kind, "model": model, "n": len(files),
                                    "s": round(time.time() - t0, 2), "t": round(time.time(), 1)}) + "\n")
        except OSError:
            pass
    return txt


class Engine:
    """The engine with its vision going through look() — handed to a shared module (photofx's photo picks) so its
    vision calls are downscaled, cached and cheap without editing the module. Every other attribute is the engine's."""

    def __init__(self, engine, kind: str = "xedit.vision", model: str = None):
        self._e, self._kind, self._model = engine, kind, model

    def __getattr__(self, name):
        return getattr(self._e, name)

    def claude_vision(self, prompt, image_paths, model=None, max_tokens=2000):
        return look(self._e, prompt, list(image_paths or []), kind=self._kind, max_tokens=max_tokens,
                    model=self._model)
