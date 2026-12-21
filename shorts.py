"""shorts.py — the Short-form studio's engine room: one product in, N vertical sales videos out.

    new_batch(mode="topic")             an empty batch: the studio starts with the character (Robin 2026-10-22)
    set_character(batch_id, choice)     the Character step: a library presenter or your own photo + the voice (kept;
                                        drawn by cast() once the topic or the product names the scene)
    set_topic(batch_id, fields) + topic(batch_id)   the Niche & topic step: a topic card (shorts_brief.analyse_topic,
                                        no product) and the character drawn in its scene
    new_batch(files, text, url, offer)  a product (photos, a link, a few words, or one of your Products) → a batch
    add_product(batch_id, files, …)     the same for a batch that started with its character ("Promote a product")
    analyse(batch_id)                   the brief (shorts_brief) + a packshot with its background removed
    suggest_personas(batch_id)          three characters who could sell it
    cast(batch_id, choice)              the character's 9:16 master keyframe (library face / generated / upload) and
                                        a voice matched to it (shorts_voice) unless the user picked one
    recast_voice(batch_id)              match the character's voice again (ignores the current one)
    plan(batch_id, settings)            N concepts and their scripts (shorts_brief)
    write(batch_id, n, …)               one script again, or your edits saved (and linted)
    enqueue(batch_id, [n…], submit)     one queue spec per video (kind "shorts"); app.py runs them one at a time
    run(spec, sink)                     voice → keyframes → presenter → action shots → edit → exports → publish
    estimate(settings, script)          what a video and the batch cost, for every budget tier

A batch lives in OUTPUT_ROOT/shorts/_batches/<id>/ (batch.json + product/ + persona/ + scripts/), each video in
OUTPUT_ROOT/shorts/_work/<slug>/ like every other Frontier video, so the library, In Progress and the file routes
find it with no special case. Everything a step makes is a file, and a step whose file is there and still matches
its inputs is not done again: a run that stopped (a crash, a restart, no credit) starts again where it was.

The paid calls are the voice (ElevenLabs) and everything in shorts_shots (pictures, clips, lip-sync). With
FRONTIER_SHORTS_DRY=1 each of them is a local stand-in and the whole chain costs nothing.
"""

import hashlib
import io
import json
import os
import re
import secrets
import shutil
import threading
import time
import traceback
from pathlib import Path

import shorts_common as sc

HERE = Path(__file__).resolve().parent
PERSONA_CACHE = Path.home() / ".frontier" / "shorts_personas"     # master keyframes, shared by every batch
LIBRARY_FILE = HERE / "shorts" / "library.json"                   # formats / hooks (shorts_brief owns it)

MAX_IMAGES = 6
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_SIDE = 2048                      # product photos are kept at most this many pixels on the long side
LENGTHS = (20, 30, 45, 60)
MAX_COUNT = 20
CAPTION_STYLES = ("editorial", "punch", "clean", "none")
LOOKS = ("classic", "fire")          # fire: split blocks with a white paper panel and motion graphics (shorts_fire.py)
# standard: the studio voice (Eleven v4), lip-synced by the tier's talking engines (HeyGen …) | flow: Veo 3.1 speaks
# every presenter line itself, voice-changed into the same studio voice (shorts_flow.py — the partner's Google Flow way)
TALK_ENGINES = ("standard", "flow")
CTA_KINDS = ("bio", "shop", "comment", "url", "custom", "follow")
EXPORTS = ("master", "ad_cut", "teaser")
WORDS_PER_S = 2.6                    # ≈ 155 words a minute: the pace of the reference ads
CHARS_PER_S = 15.0                   # ≈ characters of script per spoken second (voice price)
ELEVEN_USD_PER_1K = 0.08             # Eleven v4 API list price per 1,000 characters (2026-10)

DEFAULT_SETTINGS = {
    "count": 5, "seconds": 45, "language": "English", "formats": ["auto"],
    "cta": {"kind": "bio", "text": ""}, "caption_style": "editorial", "music": True, "ai_label": False,
    # a new batch starts on smart (pro's engines only where they show, ≈ $2.25 of shots per 30 s); an old batch keeps
    # the tier saved in its batch.json and every video the tier in its run_spec.json
    "budget": {"tier": sc.DEFAULT_TIER, "usd_per_video": 0.0}, "exports": ["master", "ad_cut", "teaser"],
    # reach = pure value, no pitch (comment keyword + follow); sell = the product video. "auto": 2 reach : 1 sell
    # from three videos up, sell only below that (shorts_brief.batch_tracks)
    "mix": "auto",
    # the voice as if recorded on a phone in a small real room (shorts_room, final mix only): off | light | more
    "voice_room": "light",
    "look": "classic",
    "talk_engine": "standard",
}
MIX_MODES = ("auto", "reach", "sell")
ROOM_CHOICES = ("off", "light", "more")

# What a tier gets, in six words (the Budget step's chips)
TIER_LINES = {
    "lean": "HeyGen presenter, animated photo inserts",
    "standard": "HeyGen presenter plus AI action shots",
    "smart": "Best engines only where they show",
    "pro": "1080p action shots, lip-synced moving presenter",
    "premium": "Top models, two takes per shot",
}

# A format's shot mix when neither the script nor shorts_shots says better: share of the video's seconds per type
DEFAULT_MIX = {"talk": 0.55, "talk_action": 0.10, "hands": 0.12, "broll": 0.05, "metaphor": 0.04, "product": 0.10,
               "card": 0.04}

# $ per unit when shorts_shots has no price of its own (list prices 2026-10-11, BUILD_SPEC §11: kie routes where
# cheaper; HeyGen = measured 0.40 cr/s × $0.048). shorts_shots.estimate / price replace these when they exist.
_HEYGEN_CR_S = 0.40
_FALLBACK_PRICE = {
    "keyframe": {"lean": 0.016, "standard": 0.025, "smart": 0.03, "pro": 0.09, "premium": 0.18},  # per picture
    "talk": {"lean": 0.0192, "standard": 0.0192, "smart": 0.0192, "pro": 0.0192, "premium": 0.0192},  # /s (HeyGen)
    "talk_action": {"lean": 0.0192, "standard": 0.07, "smart": 0.154, "pro": 0.154, "premium": 0.40},  # i2v + sync
    "hands": {"lean": 0.0, "standard": 0.02, "smart": 0.05, "pro": 0.07, "premium": 0.40},
    "broll": {"lean": 0.0, "standard": 0.02, "smart": 0.05, "pro": 0.07, "premium": 0.40},
    "metaphor": {"lean": 0.0, "standard": 0.02, "smart": 0.05, "pro": 0.07, "premium": 0.40},
    "product": {"lean": 0.0, "standard": 0.0, "smart": 0.0225, "pro": 0.07, "premium": 0.20},
    "card": {"lean": 0.0, "standard": 0.0, "smart": 0.0, "pro": 0.0, "premium": 0.0},
}
# HeyGen credits per second of each type (the presenter's seconds on the plan)
_HEYGEN_TYPES = {"lean": ("talk", "talk_action"), "standard": ("talk",), "smart": ("talk",), "pro": ("talk",),
                 "premium": ("talk",)}


def _print(msg: str) -> None:
    print(f"  {msg}", flush=True)


def _mv():
    import make_video
    return make_video


def _mod(name: str):
    """A sibling module of the studio, or None when it is missing or broken (logged once by the caller)."""
    try:
        return __import__(name)
    except Exception as e:                                       # noqa: BLE001 - a broken module never kills the app
        _print(f"⚠ {name}.py could not be loaded: {str(e)[:160]}")
        return None


def _fn(module, *names):
    """The first of these functions the module has (the other roles' canonical names and their aliases)."""
    if module is None:
        return None
    for n in names:
        f = getattr(module, n, None)
        if callable(f):
            return f
    return None


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _clean_err(e) -> str:
    msg = str(e) if not isinstance(e, SystemExit) else str(e.code if e.code is not None else "stopped")
    msg = re.sub(r"\s+", " ", msg or e.__class__.__name__).strip()
    return msg[:400]


def _text(v, cap: int = 4000) -> str:
    return str(v if v is not None else "").replace("\x00", "").strip()[:cap]


# ── batches on disk ─────────────────────────────────────────────────────────────
_LOCKS: dict = {}
_LOCKS_GUARD = threading.Lock()


def _lock(batch_id: str) -> threading.RLock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(batch_id, threading.RLock())


def _bfile(batch_id: str) -> Path:
    return sc.batch_dir(batch_id) / "batch.json"


def exists(batch_id: str) -> bool:
    try:
        return _bfile(batch_id).is_file()
    except ValueError:
        return False


def load(batch_id: str) -> dict:
    """batch.json of a batch; KeyError when there is none (ValueError for an id that is not one)."""
    f = _bfile(batch_id)
    b = sc.read_json(f)
    for wait in (0.05, 0.2):
        if isinstance(b, dict) or not f.is_file():
            break
        time.sleep(wait)                     # Windows: caught in the instant another thread swapped the file in
        b = sc.read_json(f)
    if not isinstance(b, dict):
        raise KeyError(f"There is no short-form batch {batch_id!r} on this computer.")
    return b


def _write_batch(batch_id: str, b: dict) -> None:
    """batch.json written atomically. On Windows the swap fails while another request has the file open for its
    read (no FILE_SHARE_DELETE): try again for a moment instead of failing the step."""
    for attempt in range(6):
        try:
            sc.write_json(_bfile(batch_id), b)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.05 * (attempt + 1))


def update(batch_id: str, fn) -> dict:
    """Read batch.json, let fn change it in place, write it back — one writer at a time per batch."""
    with _lock(batch_id):
        b = load(batch_id)
        fn(b)
        _write_batch(batch_id, b)
        return b


def _concept(b: dict, index: int) -> dict:
    for c in b.get("concepts") or []:
        if int(c.get("index") or 0) == int(index):
            return c
    raise KeyError(f"This batch has no video #{index}.")


def batches(limit: int = 100) -> list:
    """Every batch, newest first, as the list page shows it."""
    root = sc.batches_root()
    out = []
    try:
        dirs = [d for d in root.iterdir() if d.is_dir() and (d / "batch.json").is_file()]
    except OSError:
        return out
    for d in dirs:
        b = sc.read_json(d / "batch.json")
        if not isinstance(b, dict):
            continue
        cs = b.get("concepts") or []
        done = sum(1 for c in cs if c.get("state") == "done")
        busy = sum(1 for c in cs if c.get("state") in ("queued", "rendering"))
        usd = 0.0
        for c in cs:
            try:
                if c.get("slug"):
                    usd += float((sc.read_json(sc.work_dir(c["slug"]) / "costs.json", {}) or {}).get("usd_total") or 0)
            except (ValueError, TypeError):
                pass
        poster = ""
        for rel in ("persona/master.jpg", "product/packshot.png", "product/p1.jpg", "persona/upload.jpg"):
            if (d / rel).is_file():
                poster = f"/api/shorts/{d.name}/media/{rel}"
                break
        if not poster and (b.get("character") or {}).get("avatar_id"):
            # a batch that has its character but nothing drawn yet: the library face
            poster = f"/api/studio/avatar/{b['character']['avatar_id']}.jpg?w=480"
        name = (b.get("product") or {}).get("name", "") or ((b.get("topic") or {}).get("topic") or "") or \
            ((b.get("character") or {}).get("name") or "")
        out.append({"id": d.name, "created": b.get("created", ""), "product": {"name": name}, "mode": batch_mode(b),
                    "count": len(cs), "done": done, "busy": busy,
                    "state": "rendering" if busy else ("done" if cs and done == len(cs) else
                                                       "draft" if cs else "new"),
                    "poster": poster, "usd_total": round(usd, 2), "mtime": (d / "batch.json").stat().st_mtime})
    out.sort(key=lambda r: r["mtime"], reverse=True)
    return out[:limit]


# ── long steps in the background (Claude, pictures): their state lives in batch.json ─────────────────────────────
_TASKS: dict = {}                    # (batch_id, name) -> Thread of THIS process
_TASKS_LOCK = threading.Lock()


def _set_task(batch_id: str, name: str, **kv) -> None:
    def fn(b):
        t = (b.setdefault("tasks", {})).setdefault(name, {})
        t.update(kv)
    try:
        update(batch_id, fn)
    except (KeyError, ValueError, OSError):
        pass


def task_running(batch_id: str, name: str) -> bool:
    """Lock-free on purpose: view() asks while it holds the batch's lock, start_task takes the locks the other way."""
    t = _TASKS.get((batch_id, name))
    return bool(t is not None and (t.is_alive() or t.ident is None))      # ident None: made, about to start


def _task_log(batch_id: str, name: str):
    last = {"at": 0.0}

    def log(msg) -> None:
        msg = str(msg)
        _print(f"[shorts {batch_id} · {name}] {msg.strip()}")
        now = time.time()
        if now - last["at"] >= 0.5:                 # the page polls about once a second
            last["at"] = now
            _set_task(batch_id, name, line=msg.strip()[:300])
    return log


def start_task(batch_id: str, name: str, fn, *args, **kw) -> bool:
    """fn(batch_id, *args, log=…, **kw) in a thread; False when that task of this batch is already running.
    batch.json tasks[name] = {status: running|done|error, started, ended, line, error}."""
    load(batch_id)                                       # a missing batch fails here, not in the thread
    key = (batch_id, name)

    def body():
        log = _task_log(batch_id, name)
        try:
            fn(batch_id, *args, log=log, **kw)
            _set_task(batch_id, name, status="done", ended=_now())
        except BaseException as e:                       # noqa: BLE001 - Claude's layer can sys.exit; never the app
            msg = _clean_err(e)
            _print(f"⚠ shorts {batch_id} {name}: {msg}")
            if not isinstance(e, (ValueError, KeyError, RuntimeError, SystemExit)):
                traceback.print_exc()
            _set_task(batch_id, name, status="error", ended=_now(), error=msg, line=msg[:300])

    with _TASKS_LOCK:
        if task_running(batch_id, name):
            return False
        th = threading.Thread(target=body, daemon=True, name=f"shorts-{name}")
        _TASKS[key] = th
    # outside _TASKS_LOCK: update() takes the batch's lock, and view() holds that one while it asks task_running
    _set_task(batch_id, name, status="running", started=_now(), ended=None, line="", error=None)
    th.start()
    return True


def _stale_tasks(b: dict) -> bool:
    """A task batch.json says is running that no thread of this Frontier runs: it died with a restart."""
    changed = False
    for name, t in (b.get("tasks") or {}).items():
        if isinstance(t, dict) and t.get("status") == "running" and not task_running(b.get("id", ""), name):
            t.update(status="error", ended=_now(), error="Frontier was restarted while this ran — run it again.")
            changed = True
    return changed


# ── settings ────────────────────────────────────────────────────────────────────
def clean_settings(d, base: dict = None) -> dict:
    """The Videos + Budget steps' choices, each checked; anything missing or wrong keeps the base's value."""
    out = json.loads(json.dumps(base if isinstance(base, dict) else DEFAULT_SETTINGS))
    for k, v in DEFAULT_SETTINGS.items():
        out.setdefault(k, json.loads(json.dumps(v)))
    d = d if isinstance(d, dict) else {}
    if "count" in d:
        try:
            out["count"] = max(1, min(MAX_COUNT, int(d["count"])))
        except (TypeError, ValueError):
            pass
    if "seconds" in d:
        try:
            s = int(float(d["seconds"]))
            out["seconds"] = min(LENGTHS, key=lambda x: abs(x - s))
        except (TypeError, ValueError):
            pass
    if isinstance(d.get("language"), str) and re.fullmatch(r"[A-Za-zÀ-ž ()\-]{2,40}", d["language"].strip()):
        out["language"] = d["language"].strip()
    if isinstance(d.get("formats"), list):
        f = [re.sub(r"[^a-z0-9_\-]", "", str(x).lower())[:40] for x in d["formats"][:20]]
        f = [x for x in f if x]
        out["formats"] = f or ["auto"]
    if isinstance(d.get("cta"), dict):
        kind = str(d["cta"].get("kind") or out["cta"].get("kind") or "bio").lower()
        prod = str(d["cta"].get("product") or (out.get("cta") or {}).get("product") or "show").lower()
        out["cta"] = {"kind": kind if kind in CTA_KINDS else "bio", "text": _text(d["cta"].get("text"), 300),
                      # show: the product may appear | dm: never on screen, the comment brings it in the DM (ManyChat)
                      "product": "dm" if prod == "dm" else "show"}
        if d["cta"].get("url"):
            out["cta"]["url"] = _text(d["cta"]["url"], 500)
    if str(d.get("caption_style") or "").lower() in CAPTION_STYLES:
        out["caption_style"] = str(d["caption_style"]).lower()
    if str(d.get("look") or "").lower() in LOOKS:
        out["look"] = str(d["look"]).lower()
    if str(d.get("talk_engine") or "").lower() in TALK_ENGINES:
        out["talk_engine"] = str(d["talk_engine"]).lower()
    if "reference" in d:                                 # remake a reference video (shorts_ref.py); {} = none
        r = d["reference"] if isinstance(d.get("reference"), dict) else {}
        url = _text(r.get("url"), 500)
        url = url if re.match(r"^https?://", url or "") else ""
        f = str(r.get("file") or "")
        f = f if re.fullmatch(r"refs/[\w.\-]{1,120}", f) else ""
        out["reference"] = {"url": url, "file": f, "changes": _text(r.get("changes"), 1500)} if (url or f) else {}
    for k in ("music", "ai_label", "ad_label"):          # ad_label: the "#ad" part of the disclosure (shorts_brief)
        if k in d:
            out[k] = bool(d[k])
    if isinstance(d.get("budget"), dict):
        tier = str(d["budget"].get("tier") or out["budget"].get("tier") or sc.DEFAULT_TIER).lower()
        try:
            cap = max(0.0, min(500.0, float(d["budget"].get("usd_per_video") or 0)))
        except (TypeError, ValueError):
            cap = float(out["budget"].get("usd_per_video") or 0)
        if tier not in sc.TIERS:                          # an unknown tier keeps the one the settings had
            tier = str(out["budget"].get("tier") or "")
            tier = tier if tier in sc.TIERS else sc.DEFAULT_TIER
        out["budget"] = {"tier": tier, "usd_per_video": round(cap, 2)}
    if isinstance(d.get("exports"), list):
        ex = [str(x) for x in d["exports"] if str(x) in EXPORTS]
        out["exports"] = ["master"] + [x for x in ex if x != "master"]
    if "mix" in d:
        out["mix"] = clean_mix(d["mix"])
    if "voice_room" in d:
        out["voice_room"] = _room_choice(d["voice_room"], out.get("voice_room") or "light")
    return out


def _room_choice(v, default: str = "light") -> str:
    """settings.voice_room: "off" | "light" ("A little") | "more"; True → light, False → off, unknown → default."""
    try:
        import shorts_room
        return shorts_room.choice(v, default)
    except Exception:                                            # noqa: BLE001
        t = str(v).strip().lower() if not isinstance(v, bool) else ("light" if v else "off")
        return t if t in ROOM_CHOICES else default


def clean_mix(v):
    """settings.mix: "auto" | "reach" | "sell" | {"reach": r, "sell": s} (also "2:1"); anything else is "auto"."""
    if isinstance(v, str):
        t = v.strip().lower()
        if t in MIX_MODES:
            return t
        m = re.fullmatch(r"(\d{1,2})\s*[:/]\s*(\d{1,2})", t)
        v = {"reach": int(m.group(1)), "sell": int(m.group(2))} if m else None
    if isinstance(v, dict):
        try:
            r, s = max(0, min(10, int(v.get("reach") or 0))), max(0, min(10, int(v.get("sell") or 0)))
        except (TypeError, ValueError):
            return "auto"
        if r and s:
            return {"reach": r, "sell": s}
        return "reach" if r else "sell" if s else "auto"
    return "auto"


# ── 1. a product becomes a batch ────────────────────────────────────────────────
def _raw_of(item) -> tuple:
    """(name, bytes) of an upload: a (name, bytes) pair, bytes, or a path on this computer."""
    if isinstance(item, (tuple, list)) and len(item) == 2:
        return str(item[0] or "photo"), bytes(item[1] or b"")
    if isinstance(item, (bytes, bytearray)):
        return "photo", bytes(item)
    p = Path(item)
    if p.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError(f"{p.name} is over {MAX_IMAGE_BYTES // (1024 * 1024)} MB — export a smaller one.")
    return p.name, p.read_bytes()


_HEIF = {"tried": False}


def _heif() -> None:
    """iPhone photos (HEIC) open too when pillow-heif is installed; without it they get the "use JPG" sentence."""
    if _HEIF["tried"]:
        return
    _HEIF["tried"] = True
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except Exception:                                            # noqa: BLE001 - optional
        pass


def _picture(raw: bytes, name: str = "photo", max_side: int = MAX_SIDE, min_side: int = 160):
    """bytes → an upright RGB PIL picture at most max_side on its long side (ValueError when it is not one)."""
    from PIL import Image, ImageOps
    _heif()
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError(f"{name} is over {MAX_IMAGE_BYTES // (1024 * 1024)} MB — export a smaller one.")
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
        im = ImageOps.exif_transpose(im)
    except Exception as e:                                       # noqa: BLE001 - PIL raises many kinds
        raise ValueError(f"Frontier cannot read {name} as a picture — use JPG, PNG or WebP "
                         "(an iPhone HEIC photo: export it as JPG).") from e
    if im.mode in ("RGBA", "LA", "P", "PA"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))        # a cut-out product on white, not on black
        bg.paste(im, mask=im.split()[-1])
        im = bg
    im = im.convert("RGB")
    if min(im.size) < min_side:
        raise ValueError(f"{name} is too small ({im.width}x{im.height}) — use a photo at least {min_side} px.")
    if max(im.size) > max_side:
        im.thumbnail((max_side, max_side), Image.LANCZOS)
    return im


def _save_jpg(im, dest: Path, quality: int = 92) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.{os.getpid()}.tmp")
    im.save(tmp, "JPEG", quality=quality, optimize=True)
    tmp.replace(dest)
    return dest


def _check_url(url: str) -> str:
    """The product link, only when it is http(s) on the public internet (studio_api's guard: never this computer
    or the local network)."""
    url = (url or "").strip()
    if not url:
        return ""
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    import studio_api
    studio_api._public_url(url)                  # ValueError with a sentence the page shows as it is
    return url


def _offer_info(slug: str) -> dict:
    """A product made in Frontier's Products page (offers/<slug>) as words + its cover."""
    import offer
    try:
        o = offer.load(slug)
    except BaseException as e:                   # noqa: BLE001 - offer.load sys.exits on a missing product
        raise ValueError("That product is not on this computer any more.") from e
    p = o.get("product") or {}
    pr = o.get("pricing") or {}
    lines = [str(p.get("title") or slug)]
    for k in ("subtitle", "promise", "format"):
        if p.get(k):
            lines.append(str(p[k]))
    try:
        if pr:
            lines.append("Price: " + offer.money(pr.get("single", 3800), pr.get("currency", "usd")))
    except Exception:                                            # noqa: BLE001
        pass
    url = ""
    try:
        dom = offer.site_domain(o)
        url = f"https://{dom}" if dom else ""
    except Exception:                                            # noqa: BLE001
        pass
    if url:
        lines.append(f"Where to buy: {url}")
    cover = None
    try:
        c = offer.cover_file(slug)
        cover = c if Path(c).is_file() else None
    except Exception:                                            # noqa: BLE001
        cover = None
    return {"slug": slug, "text": "\n".join(lines), "url": url, "cover": cover}


def _new_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)


def batch_mode(b: dict) -> str:
    """"topic" (value videos with no product: a topic card, or a batch that started with its character and has no
    product yet) | "product" (a product batch — every batch made before 2026-10-22)."""
    p = (b or {}).get("product") or {}
    if p:
        return "topic" if str(p.get("kind") or "") == "topic" else "product"
    return "topic" if str((b or {}).get("mode") or "") == "topic" else "product"


# what a batch that starts with its character starts on: nothing to sell, so "Follow for more". No "#ad" either:
# shorts_brief.normalise_settings leaves it out for a topic card and puts it in for a product (ad_label not stored)
TOPIC_SETTINGS = {"cta": {"kind": "follow", "text": ""}}


def _product_inputs(files=(), text: str = "", url: str = "", offer_slug: str = "") -> tuple:
    """(pictures, text, url, offer info) of the Product step, every photo checked — ValueError with a sentence."""
    text = _text(text, 8000)
    offer_slug = re.sub(r"[^a-z0-9-]", "", str(offer_slug or "").lower())[:60]
    items = list(files or [])
    if len(items) > MAX_IMAGES:
        raise ValueError(f"At most {MAX_IMAGES} photos — leave out {len(items) - MAX_IMAGES}.")
    pics = []
    for it in items:
        name, raw = _raw_of(it)
        if raw:
            pics.append(_picture(raw, Path(name).name[:80] or "photo"))
    url = _check_url(url) if (url or "").strip() else ""
    off = _offer_info(offer_slug) if offer_slug else None
    return pics, text, url, offer_slug, off


def new_batch(files=(), text: str = "", url: str = "", offer_slug: str = "", log=None, mode: str = "") -> str:
    """A new batch. With the Product step's inputs (0–6 photos, a few words, a link, or one of your Products) a
    product batch as before; with none and mode "topic" an empty batch that starts with its character (Robin
    2026-10-22: "nejprve ten první krok je vybrat avatar, charakter, pak dál") — the niche and topic, or a product,
    come after it. Every photo is checked before anything is written; ValueError (with a sentence) otherwise."""
    log = log or _print
    pics, text, url, offer_slug, off = _product_inputs(files, text, url, offer_slug)
    if not (pics or text or url or off):
        if str(mode or "").lower() != "topic":
            raise ValueError("Add a photo, a link or a few words about the product.")
        bid = _new_id()
        d = sc.batch_dir(bid)
        (d / "product").mkdir(parents=True, exist_ok=False)
        b = {"id": bid, "created": _now(), "mode": "topic", "input": {}, "product": {}, "topic": {}, "character": {},
             "personas": [], "persona": {}, "settings": clean_settings(TOPIC_SETTINGS), "concepts": [], "tasks": {},
             "costs": []}
        sc.write_json(d / "batch.json", b)
        log(f"shorts: new batch {bid} — it starts with the character")
        return bid
    bid = _new_id()
    d = sc.batch_dir(bid)
    pd = d / "product"
    pd.mkdir(parents=True, exist_ok=False)
    names = []
    for im in pics:
        names.append(_save_jpg(im, pd / f"p{len(names) + 1}.jpg").name)
    if off and off.get("cover") and len(names) < MAX_IMAGES:
        try:
            names.append(_save_jpg(_picture(Path(off["cover"]).read_bytes(), "the product cover"),
                                   pd / f"p{len(names) + 1}.jpg").name)
        except (OSError, ValueError) as e:
            log(f"⚠ the product's cover could not be used ({e})")
    words = "\n\n".join(x for x in (text, (off or {}).get("text", "")) if x)
    if not url and off and off.get("url"):
        url = off["url"]
    sc.write_json(pd / "input.json", {"text": words, "url": url, "offer": offer_slug, "images": names, "at": _now()})
    (pd / "text.txt").write_text(words + ("\n" if words else ""), encoding="utf-8")
    if url:
        (pd / "url.txt").write_text(url + "\n", encoding="utf-8")
    b = {"id": bid, "created": _now(), "input": {"text": words, "url": url, "offer": offer_slug, "images": names},
         "product": {}, "personas": [], "persona": {}, "settings": clean_settings({}), "concepts": [], "tasks": {},
         "costs": []}
    sc.write_json(d / "batch.json", b)
    log(f"shorts: new batch {bid} — {len(names)} photo(s){', a link' if url else ''}"
        f"{', a product' if offer_slug else ''}{', a description' if text else ''}")
    return bid


_PRODUCT_INPUTS = ("input.json", "text.txt", "url.txt", "page.json", "page.txt", "page.html", "packshot.png",
                   "packshot.json", "product.json")


def _retire_product_files(batch_id: str, log=None) -> int:
    """The batch's earlier product (or topic) inputs moved aside to product/_previous/<time>/: a topic batch must
    never find an old packshot or photo (the editor and the keyframes look for product/packshot.png and p1.jpg), and
    a new product never reads the old one's words. Moved, not deleted. Returns how many files moved."""
    pd = sc.batch_dir(batch_id) / "product"
    if not pd.is_dir():
        return 0
    old = [p for p in pd.iterdir() if p.is_file() and (p.name in _PRODUCT_INPUTS or re.fullmatch(r"p\d+\.jpg", p.name)
                                                       or p.name.startswith("page"))]
    if not old:
        return 0
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest, k = pd / "_previous" / stamp, 2
    while dest.exists():                                 # two switches in one second: never over an earlier card
        dest, k = pd / "_previous" / f"{stamp}-{k}", k + 1
    dest.mkdir(parents=True, exist_ok=True)
    for p in old:
        shutil.move(str(p), str(dest / p.name))
    (log or _print)(f"product: the earlier inputs ({len(old)} files) moved to product/_previous/{dest.name}")
    return len(old)


def add_product(batch_id: str, files=(), text: str = "", url: str = "", offer_slug: str = "", log=None) -> dict:
    """The Niche & topic step's "Promote a product" for a batch that started with its character: the product's
    photos, words, link or one of your Products (new_batch's checks), saved as product/ inputs; analyse() reads them.
    The batch becomes a product batch: its earlier product or topic card makes way."""
    log = log or _print
    b = load(batch_id)
    if any(c.get("state") in ("queued", "rendering") for c in b.get("concepts") or []):
        raise ValueError("Some videos of this batch are still being made — wait for them, then change the product.")
    pics, text, url, offer_slug, off = _product_inputs(files, text, url, offer_slug)
    if not (pics or text or url or off):
        raise ValueError("Add a photo, a link or a few words about the product.")
    _retire_product_files(batch_id, log)
    pd = sc.batch_dir(batch_id) / "product"
    pd.mkdir(parents=True, exist_ok=True)
    names = []
    for im in pics:
        names.append(_save_jpg(im, pd / f"p{len(names) + 1}.jpg").name)
    if off and off.get("cover") and len(names) < MAX_IMAGES:
        try:
            names.append(_save_jpg(_picture(Path(off["cover"]).read_bytes(), "the product cover"),
                                   pd / f"p{len(names) + 1}.jpg").name)
        except (OSError, ValueError) as e:
            log(f"⚠ the product's cover could not be used ({e})")
    words = "\n\n".join(x for x in (text, (off or {}).get("text", "")) if x)
    if not url and off and off.get("url"):
        url = off["url"]
    sc.write_json(pd / "input.json", {"text": words, "url": url, "offer": offer_slug, "images": names, "at": _now()})
    (pd / "text.txt").write_text(words + ("\n" if words else ""), encoding="utf-8")
    if url:
        (pd / "url.txt").write_text(url + "\n", encoding="utf-8")

    def fn(b2):
        b2["input"] = {"text": words, "url": url, "offer": offer_slug, "images": names}
        b2["product"] = {}
        b2["mode"] = "product"
        st = dict(b2.get("settings") or {})
        st.pop("ad_label", None)                         # a product video discloses the ad again ("#ad")
        b2["settings"] = clean_settings({}, st)
    update(batch_id, fn)
    log(f"shorts: product for {batch_id} — {len(names)} photo(s){', a link' if url else ''}"
        f"{', a product' if offer_slug else ''}{', a description' if text else ''}")
    return load(batch_id)


# ── 2. the product page (only through studio_api's public-link guard) ───────────
def _page_parts(html: str, base_url: str) -> dict:
    """Visible text, title, description, og:image and any JSON-LD Product of a page."""
    from html.parser import HTMLParser
    from urllib.parse import urljoin

    class P(HTMLParser):
        SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "canvas"}

        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.depth, self.text, self.meta, self.ld, self.in_ld, self.title, self.in_title = 0, [], {}, [], False, "", False

        def handle_starttag(self, tag, attrs):
            a = {k.lower(): (v or "") for k, v in attrs}
            if tag == "meta":
                key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
                if key and a.get("content"):
                    self.meta.setdefault(key, a["content"].strip())
            elif tag == "script" and "ld+json" in a.get("type", "").lower():
                self.in_ld = True
            elif tag == "title":
                self.in_title = True
            if tag in self.SKIP:
                self.depth += 1
            elif tag in ("p", "br", "li", "div", "h1", "h2", "h3", "h4", "tr", "section", "article"):
                self.text.append("\n")

        def handle_endtag(self, tag):
            if tag in self.SKIP and self.depth:
                self.depth -= 1
            if tag == "script":
                self.in_ld = False
            if tag == "title":
                self.in_title = False

        def handle_data(self, data):
            if self.in_ld:
                self.ld.append(data)
            elif self.in_title:
                self.title += data
            elif not self.depth:
                self.text.append(data)

    p = P()
    try:
        p.feed(html)
        p.close()
    except Exception:                                            # noqa: BLE001 - a broken page still gave what it gave
        pass
    lines, seen = [], set()
    for ln in "".join(p.text).splitlines():
        ln = re.sub(r"\s+", " ", ln).strip()
        if len(ln) < 2 or ln in seen:
            continue
        seen.add(ln)
        lines.append(ln)
    product = {}
    for raw in p.ld:
        try:
            data = json.loads(raw.strip())
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            x = stack.pop(0)
            if isinstance(x, dict):
                if "@graph" in x and isinstance(x["@graph"], list):
                    stack.extend(x["@graph"])
                t = x.get("@type")
                if (t == "Product" or (isinstance(t, list) and "Product" in t)) and not product:
                    offers = x.get("offers")
                    offers = offers[0] if isinstance(offers, list) and offers else offers
                    img = x.get("image")
                    img = img[0] if isinstance(img, list) and img else img
                    img = img.get("url") if isinstance(img, dict) else img
                    brand = x.get("brand")
                    product = {"name": _text(x.get("name"), 300), "description": _text(x.get("description"), 2000),
                               "brand": _text(brand.get("name") if isinstance(brand, dict) else brand, 120),
                               "image": urljoin(base_url, str(img)) if img else "",
                               "price": _text((offers or {}).get("price") if isinstance(offers, dict) else "", 40),
                               "currency": _text((offers or {}).get("priceCurrency") if isinstance(offers, dict) else "",
                                                 10)}
    m = p.meta
    og = m.get("og:image") or m.get("og:image:url") or m.get("twitter:image") or product.get("image") or ""
    return {"title": _text(m.get("og:title") or product.get("name") or p.title, 300),
            "description": _text(m.get("og:description") or m.get("description") or product.get("description"), 2000),
            "image": urljoin(base_url, og) if og else "", "product": product,
            "price": _text(m.get("product:price:amount") or m.get("og:price:amount") or product.get("price"), 40),
            "text": "\n".join(lines)[:20000]}


def _decode(raw: bytes, ctype: str) -> str:
    m = re.search(r"charset=([\w\-]+)", ctype or "", re.I) or \
        re.search(rb"<meta[^>]+charset=[\"']?([\w\-]+)", raw[:4096], re.I)
    enc = m.group(1) if m else "utf-8"
    enc = enc.decode("ascii", "ignore") if isinstance(enc, bytes) else enc
    try:
        return raw.decode(enc or "utf-8", errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _images(pd: Path) -> list:
    return sorted((p for p in pd.glob("p*.jpg") if re.fullmatch(r"p\d+\.jpg", p.name)),
                  key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))


def fetch_page(batch_id: str, log=None, force: bool = False) -> dict:
    """The product link's words → product/page.txt (+ page.json), its picture → the next product/pN.jpg.
    A link straight to a picture becomes a product photo. Never fatal: the photos and the words may be enough."""
    log = log or _print
    pd = sc.batch_dir(batch_id) / "product"
    inp = sc.read_json(pd / "input.json", {}) or {}
    url = str(inp.get("url") or "").strip()
    meta = sc.read_json(pd / "page.json", {}) or {}
    if not url or (not force and meta.get("url") == url and (pd / "page.txt").exists()):
        return meta
    import studio_api
    try:
        raw, ctype = studio_api._fetch_limited(url, timeout=15)
    except Exception as e:                                       # noqa: BLE001 - ValueError, requests errors
        log(f"⚠ the product link could not be read ({_clean_err(e)[:160]}) — going on with the photos and the words")
        sc.write_json(pd / "page.json", {"url": url, "error": _clean_err(e), "at": _now()})
        return {}
    imgs = _images(pd)
    if ctype.lower().startswith("image/"):
        if len(imgs) < MAX_IMAGES:
            try:
                _save_jpg(_picture(raw, "the linked picture"), pd / f"p{len(imgs) + 1}.jpg")
                log("product: the link is a picture — kept as a product photo")
            except ValueError as e:
                log(f"⚠ {e}")
        meta = {"url": url, "picture": True, "at": _now()}
        sc.write_json(pd / "page.json", meta)
        (pd / "page.txt").write_text("", encoding="utf-8")
        return meta
    parts = _page_parts(_decode(raw, ctype), url)
    body = "\n".join(x for x in (parts["title"], parts["description"],
                                 (f"Price: {parts['price']}" if parts["price"] else ""), parts["text"]) if x)
    (pd / "page.txt").write_text(body + "\n", encoding="utf-8")
    meta = {"url": url, "title": parts["title"], "description": parts["description"][:500], "price": parts["price"],
            "image": parts["image"], "product": parts["product"], "chars": len(body), "at": _now()}
    if parts["image"] and len(imgs) < MAX_IMAGES and inp.get("page_image") != parts["image"]:
        try:
            iraw, _ct = studio_api._fetch_limited(parts["image"], timeout=15)
            name = _save_jpg(_picture(iraw, "the page's picture"), pd / f"p{len(imgs) + 1}.jpg").name
            meta["image_file"] = name
            inp["page_image"] = parts["image"]                  # taken once, even when the page is read again
            sc.write_json(pd / "input.json", inp)
        except Exception as e:                                   # noqa: BLE001
            log(f"⚠ the page's product picture could not be used ({_clean_err(e)[:120]})")
    sc.write_json(pd / "page.json", meta)
    log(f"product: read the page — {len(body)} characters{', a picture' if meta.get('image_file') else ''}")
    return meta


# ── 3. analyse: the brief + the packshot ───────────────────────────────────────
def _has_any_key(*names) -> bool:
    return any((os.environ.get(n) or "").strip() for n in names)


def make_packshot(batch_id: str, best: str = "", log=None, force: bool = False) -> Path:
    """product/packshot.png: the best product photo with its background removed (removebg.py, a cent or so), or the
    photo itself when that is not possible — the keyframes take it as the product's reference. None: no photo."""
    log = log or _print
    pd = sc.batch_dir(batch_id) / "product"
    imgs = _images(pd)
    if not imgs:
        return None
    dest, metaf = pd / "packshot.png", pd / "packshot.json"
    m = sc.read_json(metaf, {}) or {}
    best = best or str(m.get("src") or "")            # the photo chosen before stays chosen (no second cut-out)
    src = pd / best if best and re.fullmatch(r"p\d+\.jpg", best) and (pd / best).is_file() else imgs[0]
    sig = hashlib.sha1(src.read_bytes()).hexdigest()[:16]
    if dest.is_file() and m.get("sig") == sig and not force and not (m.get("dry") and not sc.dry()):
        return dest
    from PIL import Image
    cut = False
    if not sc.dry() and _has_any_key("WAVESPEED_API_KEY", "KIE_API_KEY"):
        tmp = pd / f".packshot-cut-{os.getpid()}.png"
        try:
            import removebg
            removebg.remove(src, tmp, log=log, label="packshot")
            with Image.open(tmp) as im:
                im = im.convert("RGBA")
                box = im.split()[-1].getbbox()
                if not box or (box[2] - box[0]) * (box[3] - box[1]) < 0.02 * im.width * im.height:
                    raise RuntimeError("the cut-out came back empty")
                pad = int(0.04 * max(im.size))
                im = im.crop((max(0, box[0] - pad), max(0, box[1] - pad), min(im.width, box[2] + pad),
                              min(im.height, box[3] + pad)))
                t2 = pd / f".packshot-{os.getpid()}.png"
                im.save(t2, "PNG", optimize=True)
                t2.replace(dest)
            cut = True
            _batch_cost(batch_id, "packshot", "removebg", 1, "image", 0.01, note="background removal (estimate)")
        except Exception as e:                                   # noqa: BLE001 - the plain photo still works
            log(f"⚠ packshot: the background stayed ({_clean_err(e)[:140]}) — the photo is used as it is")
        finally:
            tmp.unlink(missing_ok=True)
    if not cut:
        with Image.open(src) as im:
            t2 = pd / f".packshot-{os.getpid()}.png"
            im.convert("RGB").save(t2, "PNG", optimize=True)
            t2.replace(dest)
    sc.write_json(metaf, {"sig": sig, "src": src.name, "cut": cut, "dry": sc.dry(), "at": _now()})
    log(f"product: packshot from {src.name}" + (" (background removed)" if cut else ""))
    return dest


def _batch_cost(batch_id: str, step: str, engine: str, units: float, unit: str, usd: float, note: str = "") -> None:
    """A paid call that belongs to the batch, not to one video (the packshot, the character)."""
    def fn(b):
        b.setdefault("costs", []).append({"at": _now(), "step": step, "engine": engine, "units": units, "unit": unit,
                                          "usd": round(float(usd), 4), "note": note})
    try:
        update(batch_id, fn)
    except (KeyError, ValueError, OSError):
        pass


def _fallback_product(pd: Path) -> dict:
    """DRY mode without shorts_brief: the product as the user described it, nothing invented."""
    inp = sc.read_json(pd / "input.json", {}) or {}
    page = sc.read_json(pd / "page.json", {}) or {}
    text = str(inp.get("text") or "").strip()
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    return {"name": (page.get("title") or first or "Your product")[:80], "what": text[:400], "who": "",
            "benefits": [], "avoid": [], "price": page.get("price") or "",
            "cta": {"kind": "url" if inp.get("url") else "bio", "url": inp.get("url") or "", "text": ""},
            "language": "English", "label_text": "", "stand_in": True}


def analyse(batch_id: str, log=None, force: bool = False) -> dict:
    """The Product step's "Analyse": the page (when there is a link), the packshot, then Claude's brief
    (shorts_brief.analyse_product → product/product.json). A second call with nothing changed is instant."""
    log = log or _print
    d = sc.batch_dir(batch_id)
    pd = d / "product"
    load(batch_id)
    fetch_page(batch_id, log, force=force)
    if not (_images(pd) or (pd / "text.txt").is_file() and (pd / "text.txt").read_text(encoding="utf-8").strip()
            or (pd / "page.txt").is_file() and (pd / "page.txt").read_text(encoding="utf-8").strip()):
        raise ValueError("There is nothing to analyse — add a photo, a link or a few words about the product.")
    make_packshot(batch_id, log=log)
    brief = _mod("shorts_brief")
    fn = _fn(brief, "analyse_product")
    if fn is not None:
        product = fn(d, log=log, force=force)
    elif _fn(brief, "analyse") is not None:
        inp = sc.read_json(pd / "input.json", {}) or {}
        page = (pd / "page.txt").read_text(encoding="utf-8") if (pd / "page.txt").is_file() else ""
        product = brief.analyse(pd, text=str(inp.get("text") or ""), page_text=page, log=log)
    elif sc.dry():
        product = _fallback_product(pd)
        log("⚠ shorts_brief.py is not installed — DRY stand-in brief (the user's own words)")
    else:
        raise RuntimeError("shorts_brief.py is missing — Frontier cannot analyse the product. Reinstall Frontier.")
    if not isinstance(product, dict) or not product:
        raise RuntimeError("The analysis came back empty — try again.")
    best = str(product.get("best_image") or "")
    if best and best != (sc.read_json(pd / "packshot.json", {}) or {}).get("src"):
        make_packshot(batch_id, best=best, log=log, force=True)
    product = _with_product_files(pd, product)
    sc.write_json(pd / "product.json", product)

    def fn2(b):
        b["product"] = product
        b["mode"] = "product"
    update(batch_id, fn2)
    log(f"product: {product.get('name') or 'analysed'}")
    _cast_stored(batch_id, log)                     # the character picked first, drawn where the product is used
    return product


def _with_product_files(pd: Path, product: dict) -> dict:
    product = dict(product)
    product["images"] = [p.name for p in _images(pd)]
    product["packshot"] = "product/packshot.png" if (pd / "packshot.png").is_file() else ""
    return product


def save_product(batch_id: str, fields: dict) -> dict:
    """The Brief step's inline edits, merged into batch.json and product/product.json (unknown fields kept)."""
    if not isinstance(fields, dict):
        raise ValueError("Nothing to save.")
    clean = {}
    for k, v in fields.items():
        k = str(k)[:40]
        if k.startswith("_") or k in ("images", "packshot"):
            continue
        if isinstance(v, str):
            clean[k] = _text(v, 4000)
        elif isinstance(v, list):
            clean[k] = [(_text(x, 600) if isinstance(x, str) else x) for x in v[:20]
                        if isinstance(x, (str, int, float, dict))]
        elif isinstance(v, (int, float, bool)) or v is None:
            clean[k] = v
        elif isinstance(v, dict):
            clean[k] = {str(a)[:40]: (_text(b, 1000) if isinstance(b, str) else b) for a, b in list(v.items())[:30]
                        if isinstance(b, (str, int, float, bool, list)) or b is None}
    pd = sc.batch_dir(batch_id) / "product"
    out = {}

    norm = _fn(_mod("shorts_brief"), "normalise_product")

    def fn(b):
        p = dict(b.get("product") or {})
        p.update(clean)
        if norm is not None:
            try:
                p = norm(p)                     # an edited short field (what, who, avoid …) flows into the full one
            except Exception as e:                               # noqa: BLE001 - the edit is kept as typed
                _print(f"⚠ product edit not normalised ({str(e)[:120]})")
        p["edited"] = True
        p = _with_product_files(pd, p)
        b["product"] = p
        out.update(p)
    update(batch_id, fn)
    disk = sc.read_json(pd / "product.json", {}) or {}
    disk.update({k: v for k, v in out.items()})
    sc.write_json(pd / "product.json", disk)
    return out


# ── 4. characters ───────────────────────────────────────────────────────────────
def _library() -> list:
    try:
        import avatar
        return avatar.library()
    except Exception:                                            # noqa: BLE001
        return []


def _voice_presets() -> list:
    d = sc.read_json(HERE / "assets" / "voices" / "elevenlabs_presets.json", {}) or {}
    return [v for v in (d.get("voices") or []) if isinstance(v, dict) and v.get("eleven_id")]


_VOICE_PREF = {"female": ("Laura", "Sarah", "Jessica", "Bella"), "male": ("Liam", "Chris", "Roger", "Brian", "Eric")}
# what a character's voice hint asks for → words in a preset's name/description that answer it. Without this every
# woman got "Laura - Enthusiast, Quirky" and every man "Liam - Energetic" — a calm 64-year-old sounded 25 and hyped.
_VOICE_TONES = (
    (("calm", "soft", "gentle", "slow", "unhurried", "soothing", "quiet", "relaxed", "low", "breathy", "breathiness",
      "mellow", "hushed", "measured", "deliberate"),
     ("relaxed", "calm", "comforting", "reassuring", "smooth", "laid", "velvety", "warm", "soft", "balanced")),
    (("energetic", "upbeat", "excited", "bubbly", "fast", "enthusiastic", "lively", "peppy", "hype", "punchy",
      "animated", "sunny"),
     ("energetic", "enthusiast", "enthusiasm", "bright", "playful", "energy", "sunny")),
    (("deep", "gravelly", "resonant", "husky", "raspy", "rich", "booming"), ("deep", "resonant", "gravelly")),
    (("authoritative", "expert", "professional", "credible", "trustworthy", "confident", "clinical", "knowledgeable",
      "polished", "articulate"),
     ("professional", "trustworthy", "knowledgable", "confident", "mature", "clear", "steady", "polished")),
    (("casual", "grounded", "down-to-earth", "natural", "friendly", "conversational", "chatty", "everyday",
      "relatable", "laid-back"),
     ("casual", "down-to-earth", "natural", "conversational", "laid", "charming", "friendly", "relaxed")),
    (("warm", "kind", "caring", "motherly", "fatherly", "nurturing"), ("warm", "comforting", "reassuring")),
    (("wise", "elder", "grandfatherly", "grandmotherly", "mature", "seasoned"), ("wise", "mature", "balanced")),
)
_VOICE_ODD = ("Harry", "Callum", "Adam")       # character voices (warrior, trickster, brash): only when named
_AGE_BAND = {"young": 0, "middle aged": 1, "middle_aged": 1, "old": 2}


def _age_band(age, hint: str = ""):
    """0 young (< 35), 1 middle aged, 2 old (58+) from the character's age or its voice hint; None when unknown."""
    n = None
    try:
        n = int(float(str(age).strip()))
    except (TypeError, ValueError):
        m = re.search(r"\b(\d{2})\s*(?:s\b|-?\s*years?\b|-year-old\b|yo\b)", hint or "")
        if m:
            n = int(m.group(1))
    if n is not None and 10 <= n <= 110:
        return 0 if n < 35 else (1 if n < 58 else 2)
    h = (hint or "").lower()
    if re.search(r"\b(elderly|senior|older|old|grandm\w*|grandf\w*)\b", h):
        return 2
    if re.search(r"\bmiddle[- ]aged\b", h):
        return 1
    if re.search(r"\b(young|teen\w*|student)\b", h):
        return 0
    return None


def default_voice(gender: str = "", hint: str = "", age="", taken=()) -> dict:
    """An ElevenLabs preset voice for a character: one named by the hint, else the preset of the right sex whose age
    and tone (from the description) fit the hint best, else a casual one of the right sex.

    taken: voice ids other characters already have (the three suggestions) — they are left out, so each card gets
    its own next-best voice; when every fitting voice is taken, the best one is shared rather than none."""
    all_rows = _voice_presets()
    g = (gender or "").lower()
    taken = {str(t) for t in (taken or ()) if t}
    rows = [v for v in all_rows if v["eleven_id"] not in taken]
    if taken and not any(g not in ("male", "female") or str(v.get("gender") or "").lower() in (g, "neutral", "")
                         for v in rows):
        rows = all_rows

    def pick(v):
        return {"provider": "elevenlabs", "voice_id": v["eleven_id"], "name": v["name"], "preview": v.get("preview", "")}
    if hint:
        for v in rows:
            # a voice NAMED in the hint ("… like Laura"): the whole capitalised name, never a piece of a word —
            # "American" holds "eric", "willing" holds "will" — and never a voice of the other sex
            if g in ("male", "female") and v.get("gender") in ("male", "female") and v.get("gender") != g:
                continue
            if v["eleven_id"] == hint.strip() or re.search(r"\b" + re.escape(v["id"]) + r"\b", hint):
                return pick(v)
    band = _age_band(age, hint)
    h = (hint or "").lower()
    asks = [(i, ans) for i, (ws, ans) in enumerate(_VOICE_TONES)
            if any(re.search(r"\b" + re.escape(w) + r"\b", h) for w in ws)]
    pref = _VOICE_PREF.get(g, ())
    best, best_s = None, None
    for v in rows:
        vg = str(v.get("gender") or "").lower()
        if g in ("male", "female") and vg in ("male", "female") and vg != g:
            continue
        text = (str(v.get("name") or "") + " " + str(v.get("description") or "")).lower()
        s = -1.0 if g in ("male", "female") and vg != g else 0.0       # a neutral voice only when nothing fits
        vb = _AGE_BAND.get(str(v.get("age") or "").lower())
        if band is not None and vb is not None:
            s += {0: 3.0, 1: 1.0}.get(abs(band - vb), -2.0)
        for i, ans in asks:
            s += min(3.0, 1.5 * sum(1 for w in ans if re.search(r"\b" + re.escape(w), text)))
        calm = any(i == 0 for i, _ in asks)
        hype = any(i == 1 for i, _ in asks)
        if calm and not hype and re.search(r"\b(energetic|enthusias\w*|quirky|fierce|brash)", text):
            s -= 2.0
        if v.get("id") in _VOICE_ODD:
            s -= 3.0
        if v.get("id") in pref:                                  # the casual UGC voices win a tie
            s += 0.2 + 0.05 * (len(pref) - pref.index(v["id"]))
        if best_s is None or s > best_s:
            best, best_s = v, s
    return pick(best) if best is not None else {}


def _clean_voice(v) -> dict:
    """A voice record {provider, voice_id, name, preview} (+ auto: true when Frontier matched it to the character
    rather than the user picking it — an auto voice is matched again for a new face; a picked one always stays)."""
    if not isinstance(v, dict) or not v.get("voice_id"):
        return {}
    prov = str(v.get("provider") or "elevenlabs").lower()
    out = {"provider": prov if prov in ("elevenlabs", "ai33", "ai84", "algrow", "wavespeed") else "elevenlabs",
           "voice_id": _text(v["voice_id"], 120), "name": _text(v.get("name"), 120),
           "preview": _text(v.get("preview"), 600)}
    if v.get("auto") is True:
        out["auto"] = True
    return out


def _clean_cast(c) -> dict:
    """persona.voice_cast as the page may show it: why this voice, 2-3 alternates, where it was found."""
    if not isinstance(c, dict):
        return {}
    alts = [dict(_clean_voice(a), reason=_text(a.get("reason"), 240)) for a in (c.get("alternates") or [])[:3]
            if isinstance(a, dict) and _clean_voice(a)]
    for a in alts:
        a.pop("auto", None)
    return {"reason": _text(c.get("reason"), 300), "alternates": alts, "source": _text(c.get("source"), 80),
            "searched": _text(c.get("searched"), 40), "wants": _text(c.get("wants"), 200),
            "lang": _text(c.get("lang"), 8), "at": _text(c.get("at"), 40)}


def _lang_of(language) -> str:
    try:
        import shorts_voice
        return shorts_voice.profile({}, str(language or "English"))["lang"]
    except Exception:                                            # noqa: BLE001
        return "en"


def match_voice(p: dict, language: str = "English", taken=(), log=None) -> tuple:
    """(voice, voice_cast) for a character with no voice the user picked: shorts_voice casts it from ElevenLabs'
    voice library (ai33's mirror of it when this ElevenLabs key may not list voices, the bundled shelf offline) to
    its sex, age, accent and vibe; the presets (default_voice) when that module is missing or fails."""
    face = ""
    if p.get("avatar_id"):
        row = next((r for r in _library() if r["id"] == p.get("avatar_id")), None)
        face = str((row or {}).get("persona") or "")
    SV = _mod("shorts_voice")
    if SV is not None:
        try:
            got = SV.cast(p, language, taken=taken, log=log, face_text=face)
            if got and _clean_voice(got.get("voice")):
                vc = _clean_cast(dict(got.get("cast") or {}, lang=_lang_of(language)))
                return dict(_clean_voice(got["voice"]), auto=True), vc
        except Exception as e:                                   # noqa: BLE001 - the presets still give a voice
            (log or _print)(f"⚠ voice: matching a voice to the character failed ({_clean_err(e)}) — a preset voice")
    voice_age = p.get("age") or ""
    if not voice_age and re.search(r"\d{2}", str(p.get("look") or face)):
        voice_age = {0: 28, 1: 45, 2: 66}.get(_age_band("", str(p.get("look") or face)), "")
    v = default_voice(p.get("gender", ""), str(p.get("voice_hint") or ""), voice_age, taken=taken)
    return (dict(v, auto=True) if v else {}), ({"reason": "ElevenLabs preset closest in sex, age and tone",
                                                 "alternates": [], "source": "ElevenLabs presets",
                                                 "lang": _lang_of(language), "at": _now()} if v else {})


def _match_avatar(p: dict, product: dict, rows: list, taken=()) -> str:
    """The library face that fits a suggested character best: same sex, words in common."""
    g = str(p.get("gender") or "").lower()
    words = set(re.findall(r"[a-z]{4,}", " ".join(str(p.get(k) or "") for k in ("archetype", "look", "setting", "why"))
                           .lower() + " " + str(product.get("what") or product.get("name") or "").lower()))
    best, score = "", -1.0
    for r in rows:
        if g in ("male", "female") and str(r.get("gender") or "").lower() != g:
            continue
        rw = set(re.findall(r"[a-z]{4,}", (" ".join(r.get("niches") or []) + " " + str(r.get("persona") or "")
                                           + " " + str(r.get("room") or "")).lower()))
        s = len(words & rw) - (5 if r["id"] in taken else 0)
        if s > score:
            best, score = r["id"], s
    return best


def suggest_personas(batch_id: str, log=None, n: int = 3) -> list:
    """Three characters who could sell this product (shorts_brief), each with the closest library face and a voice."""
    log = log or _print
    b = load(batch_id)
    product = b.get("product") or {}
    if not product:
        raise ValueError("Analyse the product first.")
    brief = _mod("shorts_brief")
    fn = _fn(brief, "suggest_personas")
    if fn is not None:
        rows = fn(product, n=n, log=log)
    elif sc.dry():
        rows = [{"archetype": "friendly everyday user", "why": "a peer, not an expert", "gender": "female"},
                {"archetype": "practical home cook", "why": "shows it in use", "gender": "male"},
                {"archetype": "honest reviewer", "why": "calm and credible", "gender": "female"}][:n]
        log("⚠ shorts_brief.py is not installed — DRY stand-in characters")
    else:
        raise RuntimeError("shorts_brief.py is missing — Frontier cannot suggest characters. Reinstall Frontier.")
    lib = _library()
    ids = {r["id"] for r in lib}
    out, taken, voices = [], [], []
    for i, r in enumerate([x for x in (rows or []) if isinstance(x, dict)][:max(1, n)]):
        p = {k: (_text(v, 1000) if isinstance(v, str) else v) for k, v in r.items()}
        if p.get("avatar_id") not in ids:
            p["avatar_id"] = _match_avatar(p, product, lib, taken)
        taken.append(p.get("avatar_id"))
        if p.get("avatar_id"):
            p["image"] = f"/api/studio/avatar/{p['avatar_id']}.jpg?w=480"
        # three cards, three voices: a voice an earlier card already has goes to the next best match for this one
        # (two suggestions with the same voice — Lily twice — made the choice between them meaningless)
        v = _clean_voice(p.get("voice"))
        if not v or v["voice_id"] in voices:
            # matched to the character (sex, age, accent of its face, vibe of its voice hint) from the voice library
            lang = str((b.get("settings") or {}).get("language") or product.get("language") or "English")
            mv_, vc = match_voice(p, lang, taken=voices, log=log)
            v = mv_ or v
            if vc:
                p["voice_cast"] = vc
        p["voice"] = v
        if v.get("voice_id"):
            voices.append(v["voice_id"])
        p["index"] = i
        out.append(p)

    def fn2(b2):
        b2["personas"] = out
    update(batch_id, fn2)
    log(f"characters: {len(out)} suggested")
    return out


def _crop_916(src: Path, dest: Path) -> Path:
    """A picture cut to 9:16 around its centre at 1080x1920 — the free stand-in for a master keyframe."""
    from PIL import Image
    with Image.open(src) as im:
        im = im.convert("RGB")
        w, h = im.size
        tw = min(w, int(round(h * 9 / 16)))
        th = min(h, int(round(tw * 16 / 9)))
        left, top = (w - tw) // 2, max(0, (h - th) // 3)
        im = im.crop((left, top, left + tw, top + th)).resize((sc.W, sc.H), Image.LANCZOS)
        return _save_jpg(im, dest)


def _to_master(path: Path, dest: Path) -> Path:
    """Whatever the image engine returned → exactly 1080x1920 JPG (cover + centre crop)."""
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        if im.size != (sc.W, sc.H):
            s = max(sc.W / im.width, sc.H / im.height)
            im = im.resize((max(sc.W, round(im.width * s)), max(sc.H, round(im.height * s))), Image.LANCZOS)
            left, top = (im.width - sc.W) // 2, (im.height - sc.H) // 2
            im = im.crop((left, top, left + sc.W, top + sc.H))
        return _save_jpg(im, dest)


def _master_prompt(p: dict, product: dict, has_ref: bool) -> str:
    who = ", ".join(x for x in (str(p.get("look") or "").strip(), str(p.get("archetype") or "").strip(),
                                str(p.get("age") or "").strip()) if x)
    setting = str(p.get("setting") or "").strip() or "a bright, lived-in home, natural window light"
    keep = ("Keep the person from the reference photo exactly: the same face, hair, age, skin and build. " if has_ref
            else "")
    return (f"{keep}Vertical 9:16 photo shot on a phone, authentic UGC creator look. "
            f"{('The person: ' + who + '. ') if who else ''}Setting: {setting}. Medium close-up from the chest up, "
            "facing the camera at eye level, mouth closed, relaxed natural expression, empty hands relaxed at chest "
            "height, sharp face, realistic skin texture, soft natural light, the background real and slightly out of "
            "focus. No text, no logos, no watermark.")


def cast(batch_id: str, choice: dict = None, log=None) -> dict:
    """The character drawn in its scene: persona/master.jpg (1080x1920) + persona.json + the voice.

    choice = {source: "library", avatar_id} | {source: "generated", persona: <suggestion index>} |
             {source: "upload", image: <bytes>, consent: true}; optional voice {provider, voice_id, name},
             setting, archetype, look. None (or no source): the Character step's stored choice (set_character).
             The master is made once per face + setting + image engine and kept in ~/.frontier/shorts_personas/,
             so a second batch with the same character costs nothing."""
    log = log or _print
    choice = dict(choice or {})
    b = load(batch_id)
    d = sc.batch_dir(batch_id)
    product = b.get("product") or {}
    if not str(choice.get("source") or "").strip():
        stored = b.get("character") or {}
        if not stored.get("source"):
            raise ValueError(NEED_CHARACTER)
        choice = {k: v for k, v in stored.items() if k not in ("at", "name", "upload_sig")}
        if stored.get("source") == "upload":
            up = d / "persona" / "upload.jpg"
            if not up.is_file():
                raise ValueError("Your photo is not in this batch any more — upload it again in the Character step.")
            choice["image"] = up.read_bytes()
    src_kind = str(choice.get("source") or "").lower()
    if src_kind not in ("library", "generated", "upload"):
        raise ValueError("Pick a character: one of the suggestions, a presenter from the library, or your own photo.")
    sugg = b.get("personas") or []
    base = {}
    try:
        if choice.get("persona") not in (None, ""):
            base = dict(sugg[int(choice["persona"])])
    except (TypeError, ValueError, IndexError):
        raise ValueError("That suggestion is not there any more — ask for new characters.")
    p = {k: base.get(k) for k in ("archetype", "why", "gender", "age", "setting", "look", "wardrobe", "voice_hint")
         if base.get(k)}
    for k in ("archetype", "setting", "look", "wardrobe", "gender", "age"):
        if choice.get(k):
            p[k] = _text(choice[k], 600)
    src, avatar_id, room = None, "", ""
    if src_kind == "library" or (src_kind == "generated" and base.get("avatar_id") and not choice.get("prompt_only")):
        avatar_id = str(choice.get("avatar_id") or base.get("avatar_id") or "")
        row = next((r for r in _library() if r["id"] == avatar_id), None)
        if row is None:
            if src_kind == "library":
                raise ValueError("That presenter is not in the library on this computer.")
            avatar_id = ""
        else:
            src = Path(row["file"])
            p.setdefault("gender", row.get("gender", ""))
            p.setdefault("look", str(row.get("persona") or "")[:300])
            room = str(row.get("room") or "")
    up_sig = ""
    if src_kind == "upload":
        if not choice.get("consent"):
            raise ValueError("Tick the box that says you may use this person's face.")
        raw = choice.get("image")
        if not raw:
            raise ValueError("No photo came with the upload.")
        im = _picture(bytes(raw), "the photo", max_side=2048, min_side=300)
        up = _save_jpg(im, d / "persona" / "upload.jpg")
        src = up
        up_sig = hashlib.sha1(up.read_bytes()).hexdigest()[:16]
    # where the short is filmed: what was asked, else the brief's place for this product (shorts_brief names its
    # places usage_scenes), else the portrait's room — a library face keeps its own room only when the brief has
    # no place: a magnesium short was being filmed in the portrait's public library
    scenes = [str(x).strip() for x in (product.get("usage_scenes") or []) if str(x).strip()] \
        if isinstance(product.get("usage_scenes"), list) else []
    scene = f"{scenes[0]}, a real lived-in place" if scenes else ""       # no light here: the scene may be at night
    p["setting"] = str(p.get("setting") or product.get("setting") or scene or room or "")
    voice_age = p.get("age") or ""
    if not voice_age and re.search(r"\d{2}", str(p.get("look") or "")):
        # a library face's age is in its description ("A 38-year-old …"): the default voice is matched to it
        voice_age = {0: 28, 1: 45, 2: 66}.get(_age_band("", str(p.get("look") or "")), "")
    tier = str(((b.get("settings") or {}).get("budget") or {}).get("tier") or "standard")
    prompt = _master_prompt(p, product, src is not None)
    dry = sc.dry()
    SH = _mod("shorts_shots")
    engine_id = ""
    try:
        engine_id = str(_fn(SH, "persona_engine")(tier)) if _fn(SH, "persona_engine") else ""
    except Exception:                                            # noqa: BLE001
        engine_id = ""
    # wardrobe too: shorts_shots draws the outfit from it when there is no look, and the prompt above omits it
    key = hashlib.sha1(json.dumps({"src": src_kind, "avatar": avatar_id, "upload": up_sig, "prompt": prompt,
                                   "wardrobe": str(p.get("wardrobe") or ""), "engine": engine_id or tier},
                                  sort_keys=True).encode("utf-8")).hexdigest()[:20]
    dest = d / "persona" / "master.jpg"
    cache = PERSONA_CACHE / f"{key}.jpg"
    usd, engine = 0.0, "cache"
    if cache.is_file() and not dry:
        _to_master(cache, dest)
        log("character: the master keyframe was made before — reused (free)")
    else:
        make = _fn(SH, "make_persona_master")
        old_fn = _fn(SH, "persona_master", "make_master", "master_keyframe")
        tmp = d / "persona" / f".master-{os.getpid()}.jpg"
        if make is not None and src is not None:
            # shorts_shots draws the SAME person in this product's setting, hands empty, face checked (≥ 0.55)
            work = d / "persona" / "master.drawn.jpg"
            side = work.with_suffix(".json")
            before = sc.read_json(side, {}) or {}
            try:
                before_m = side.stat().st_mtime_ns
            except OSError:
                before_m = None
            _call(make, src, {**p, "archetype": p.get("archetype") or "an everyday creator"}, product, work,
                  tier=tier, log=log, dry=dry)
            if not work.is_file():
                raise RuntimeError("The character picture did not come back — try again.")
            meta = sc.read_json(side, {}) or {}
            engine = str(meta.get("engine") or "shots")
            # the sidecar's usd is what the drawing cost WHEN it was drawn: a master shorts_shots found in its own
            # cache (same sidecar as before the call) cost nothing now and is not counted a second time
            try:
                after_m = side.stat().st_mtime_ns
            except OSError:
                after_m = None
            drawn_now = bool(meta) and ((meta.get("key"), meta.get("at")) != (before.get("key"), before.get("at"))
                                        or after_m != before_m)
            usd = float(meta.get("usd") or 0) if drawn_now else 0.0
            if meta.get("face") is not None:
                log(f"character: face match {float(meta['face']):.2f} against the source photo")
            shutil.copyfile(work, tmp)
        elif old_fn is not None:
            res = old_fn(src, prompt, tmp, tier, log=log, dry=dry) or {}
            if not tmp.is_file():
                raise RuntimeError("The character picture did not come back — try again.")
            usd, engine = float((res or {}).get("usd") or 0), str((res or {}).get("engine") or "shots")
        elif src is not None and dry:
            _crop_916(src, tmp)
            engine = "crop"
            log("⚠ shorts_shots.py is not installed — DRY: the photo is cut to 9:16 as it is")
        elif dry:
            sc.stand_in_image(tmp, "CHARACTER · " + (p.get("archetype") or "AI presenter"))
            engine = "dry"
        elif src is None:
            raise ValueError("This character has no face to start from — pick a presenter from the library or "
                             "upload a photo.")
        else:
            raise RuntimeError("shorts_shots.py is missing — Frontier cannot draw the character. Reinstall Frontier.")
        _to_master(tmp, dest)
        tmp.unlink(missing_ok=True)
        if not dry and engine not in ("dry", "crop"):
            PERSONA_CACHE.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(dest, cache)
            sc.write_json(cache.with_suffix(".json"), {"prompt": prompt, "source": src_kind, "avatar_id": avatar_id,
                                                       "engine": engine, "usd": usd, "at": _now()})
        if usd:
            _batch_cost(batch_id, "persona", engine, 1, "image", usd, note="the character's master keyframe")
    # the voice: one the user picked always wins (now, or kept from before); else the suggestion's own match when
    # this IS that suggestion's face; else a voice matched to this character (sex, age, accent, vibe)
    old = b.get("persona") or {}
    picked = _clean_voice(choice.get("voice"))
    old_v = _clean_voice(old.get("voice"))
    base_v = _clean_voice(base.get("voice"))
    lang = str((b.get("settings") or {}).get("language") or product.get("language") or "English")
    voice_cast = {}
    if picked and not picked.get("auto"):
        voice = picked
    elif base_v and base_v.get("auto") and (base.get("avatar_id") or "") == avatar_id and base.get("voice_cast"):
        voice, voice_cast = base_v, _clean_cast(base.get("voice_cast"))
    elif old_v and not old_v.get("auto"):
        voice = old_v
    else:
        voice, voice_cast = match_voice({**p, "avatar_id": avatar_id, "age": p.get("age") or voice_age}, lang, log=log)
        voice = voice or picked or base_v or old_v
    if voice_cast:
        log(f"character: voice {voice.get('name') or '—'} — {voice_cast.get('reason') or ''}")
    acc = ""
    try:
        import shorts_voice
        face = next((str(r.get("persona") or "") for r in _library() if r["id"] == avatar_id), "") if avatar_id else ""
        pr = shorts_voice.profile({**p, "avatar_id": avatar_id}, lang, face_text=face)
        acc = pr["accents"][0][0] if pr.get("accents") else ""
    except Exception:                                            # noqa: BLE001
        acc = ""
    persona = {"source": src_kind, "avatar_id": avatar_id, "image": "persona/master.jpg", "voice": voice,
               "archetype": p.get("archetype", ""), "why": p.get("why", ""), "setting": p.get("setting", ""),
               "gender": p.get("gender", ""), "age": p.get("age", ""), "look": p.get("look", ""),
               "wardrobe": p.get("wardrobe", ""), "voice_hint": _text(p.get("voice_hint"), 300), "accent": acc,
               "voice_cast": voice_cast, "prompt": prompt,
               "engine": engine, "usd": round(usd, 4), "consent": bool(choice.get("consent")) if src_kind == "upload"
               else None, "at": _now()}
    sc.write_json(d / "persona" / "persona.json", persona)

    def fn2(b2):
        b2["persona"] = persona
    update(batch_id, fn2)
    log(f"character: {persona['archetype'] or avatar_id or src_kind} · voice {voice.get('name') or '—'}")
    return persona


NEED_CHARACTER = "Pick a character first."


def has_character(batch_id: str, b: dict = None) -> bool:
    """Whether the batch has its cast character: persona.image set and persona/master.jpg on disk."""
    b = load(batch_id) if b is None else b
    img = str((b.get("persona") or {}).get("image") or "")
    if not img:
        return False
    try:
        return (sc.batch_dir(batch_id) / img).is_file()
    except (OSError, ValueError):
        return False


def set_voice(batch_id: str, voice: dict) -> dict:
    v = _clean_voice(voice)
    if not v:
        raise ValueError("Pick a voice.")
    out = {}

    def fn(b):
        p = b.setdefault("persona", {})
        p["voice"] = v
        if not v.get("auto") and isinstance(p.get("voice_cast"), dict) and p["voice_cast"]:
            # the user's own pick: no "matched because …" line under it any more (the alternates stay offered)
            p["voice_cast"] = dict(p["voice_cast"], reason="", picked=True)
        out.update(p)
    update(batch_id, fn)
    pf = sc.batch_dir(batch_id) / "persona" / "persona.json"
    if pf.is_file():
        sc.write_json(pf, out)
    return out


def recast_voice(batch_id: str, log=None) -> dict:
    """Match the cast character's voice again, ignoring the voice it has (a picked one included): what "find a
    better voice" and a re-voice of an older batch use. Returns the persona. Videos already queued keep the voice
    in their run_spec.json until they are queued again (POST /run)."""
    log = log or _print
    b = load(batch_id)
    p = dict(b.get("persona") or {})
    if not p:
        raise ValueError(NEED_CHARACTER)
    lang = str((b.get("settings") or {}).get("language") or (b.get("product") or {}).get("language") or "English")
    v, vc = match_voice(p, lang, log=log)
    if not v:
        raise RuntimeError("No voice fits this character — pick one with Change.")
    out = {}

    def fn(b2):
        q = b2.setdefault("persona", {})
        q["voice"], q["voice_cast"] = v, vc
        out.update(q)
    update(batch_id, fn)
    pf = sc.batch_dir(batch_id) / "persona" / "persona.json"
    if pf.is_file():
        sc.write_json(pf, out)
    log(f"voice: {v.get('name')} — {vc.get('reason') or ''}")
    return out


# ── 4b. the character first, then the niche and topic (Robin 2026-10-22) ───────────────────────────────────────
# A member (Discord #general, 10-17): "video production should start with character first not product first" and
# "without a product it can create a video … health, inspiration, travelling tips, relationship tips". The studio
# now starts with the character (set_character: who presents, kept), then the niche and topic (set_topic + topic():
# a topic card, no product) or a product (add_product + analyse); either one ends by drawing the character in its
# scene (cast). Batches made before keep their product-first data and open as product batches.
CHARACTER_FIELDS = ("archetype", "setting", "look", "wardrobe")
NEED_SUBJECT = "Pick a niche and a topic — or a product — first."


def set_character(batch_id: str, choice: dict) -> dict:
    """The Character step: a library presenter ({source: "library", avatar_id}) or your own photo ({source: "upload",
    image: <bytes>, consent: true}; a photo saved before stays when no new one comes), optional words for who they
    are (archetype) and where they film (setting), and a voice the user picked. Only the choice is kept
    (batch.json "character", the photo in persona/upload.jpg): cast() draws it once the topic or the product names
    the scene. A new face drops the old drawing, so no video is made with the face that was picked before."""
    choice = dict(choice or {})
    src = str(choice.get("source") or "").lower()
    if src not in ("library", "upload"):
        raise ValueError("Pick a presenter from the library or your own photo.")
    b = load(batch_id)
    if any(c.get("state") in ("queued", "rendering") for c in b.get("concepts") or []):
        raise ValueError("Videos of this batch are being made with this character — wait for them, then change it.")
    d = sc.batch_dir(batch_id)
    ch = {"source": src}
    if src == "library":
        aid = str(choice.get("avatar_id") or "")
        row = next((r for r in _library() if r["id"] == aid), None)
        if row is None:
            raise ValueError("That presenter is not in the library on this computer.")
        ch.update(avatar_id=aid, name=_text(choice.get("name") or row.get("name") or aid, 80),
                  gender=str(row.get("gender") or ""))
    else:
        if not choice.get("consent"):
            raise ValueError("Tick the box that says you may use this person's face.")
        up = d / "persona" / "upload.jpg"
        if choice.get("image"):
            _save_jpg(_picture(bytes(choice["image"]), "the photo", max_side=2048, min_side=300), up)
        elif not up.is_file():
            raise ValueError("No photo came with the upload.")
        ch.update(consent=True, upload_sig=hashlib.sha1(up.read_bytes()).hexdigest()[:16],
                  name=_text(choice.get("name") or "Your photo", 80))
        if choice.get("gender") in ("female", "male"):
            ch["gender"] = choice["gender"]
    for k in CHARACTER_FIELDS:
        if str(choice.get(k) or "").strip():
            ch[k] = _text(choice[k], 300)
    voice = _clean_voice(choice.get("voice"))
    if voice and not voice.get("auto"):
        ch["voice"] = voice
    old = b.get("character") or {}
    same = all(old.get(k) == ch.get(k) for k in ("source", "avatar_id", "upload_sig") + CHARACTER_FIELDS)
    ch["at"] = old.get("at") if same and old.get("at") else _now()
    redraw = not same and bool((b.get("persona") or {}).get("image"))

    def fn(b2):
        b2["character"] = ch
        if redraw:
            # the face (or its scene) picked before must not make a video any more: cast() draws the new one
            b2["persona"] = {}
    update(batch_id, fn)
    if redraw:
        for rel in ("persona/master.jpg", "persona/persona.json"):
            (d / rel).unlink(missing_ok=True)
    elif same and voice and not voice.get("auto") and (b.get("persona") or {}).get("image"):
        set_voice(batch_id, voice)                      # only the voice changed: the drawn character keeps its face
    return load(batch_id).get("character") or {}


def _cast_stored(batch_id: str, log) -> None:
    """The character the Character step picked, drawn in the scene the topic or the product names (cast — cached
    per face and scene, so the same scene costs nothing again). Nothing when the batch has no stored choice (a batch
    from before casts its own character)."""
    b = load(batch_id)
    if not (b.get("character") or {}).get("source"):
        return
    if any(c.get("state") in ("queued", "rendering") for c in b.get("concepts") or []):
        log("character: videos of this batch are being made — the character is drawn again after them")
        return
    cast(batch_id, None, log=log)


def niches() -> list:
    """The Niche & topic step's niches (shorts/niches.json through shorts_brief): [{id, name, line, examples}]."""
    fn = _fn(_mod("shorts_brief"), "niches")
    try:
        rows = fn() if fn is not None else []
    except Exception:                                            # noqa: BLE001 - the page offers "your own" then
        rows = []
    return [{"id": str(r["id"]), "name": str(r.get("name") or r["id"]), "line": str(r.get("line") or ""),
             "examples": [str(x) for x in (r.get("examples") or [])][:3]}
            for r in rows if isinstance(r, dict) and r.get("id")]


def set_topic(batch_id: str, fields: dict) -> dict:
    """The Niche & topic step's choice when the videos sell nothing: the niche (an id from shorts/niches.json or the
    user's own words), the topic, notes and the videos' language — batch.json "topic"; topic() writes the card."""
    f = dict(fields or {})
    niche, topic_ = _text(f.get("niche"), 80), _text(f.get("topic"), 300)
    if not (niche or topic_):
        raise ValueError("Pick a niche or write a topic.")
    b = load(batch_id)
    if any(c.get("state") in ("queued", "rendering") for c in b.get("concepts") or []):
        raise ValueError("Some videos of this batch are still being made — wait for them, then change the topic.")
    t = {"niche": niche, "topic": topic_, "notes": _text(f.get("notes"), 1500), "at": _now()}
    lang = str(f.get("language") or "").strip()

    def fn(b2):
        b2["topic"] = t
        b2["mode"] = "topic"
        st = dict(b2.get("settings") or {})
        st.pop("ad_label", None)                         # the card decides: a topic sells nothing, no "#ad"
        if str((st.get("cta") or {}).get("kind") or "") == "shop":
            st["cta"] = {"kind": "follow", "text": ""}  # nothing to put in a cart
        b2["settings"] = clean_settings({"language": lang} if lang else {}, st)
    update(batch_id, fn)
    return t


def topic(batch_id: str, log=None, force: bool = False) -> dict:
    """The Niche & topic step's background task: the topic card (shorts_brief.analyse_topic → product/product.json,
    kind "topic"; an earlier product of the batch moves aside), then the character drawn in the topic's scene."""
    log = log or _print
    b = load(batch_id)
    t = b.get("topic") or {}
    if not (t.get("niche") or t.get("topic")):
        raise ValueError("Pick a niche or write a topic.")
    d = sc.batch_dir(batch_id)
    pd = d / "product"
    old = sc.read_json(pd / "product.json", {}) or {}
    if (old and str(old.get("kind") or "") != "topic") or (pd / "packshot.png").is_file() \
            or any((pd / f"p{k}.jpg").is_file() for k in range(1, MAX_IMAGES + 1)):
        _retire_product_files(batch_id, log)
    pd.mkdir(parents=True, exist_ok=True)
    fn = _fn(_mod("shorts_brief"), "analyse_topic")
    if fn is None:
        raise RuntimeError("shorts_brief.py has no topics yet — update Frontier.")
    st = b.get("settings") or {}
    card = fn(d, t.get("niche") or "", t.get("topic") or "", t.get("notes") or "", st.get("language") or "English",
              persona=b.get("character") or None, log=log, force=force)
    if not isinstance(card, dict) or not card:
        raise RuntimeError("The topic card came back empty — try again.")
    card = _with_product_files(pd, card)

    def fn2(b2):
        b2["product"] = card
        b2["mode"] = "topic"
    update(batch_id, fn2)
    log(f"topic: {card.get('name') or t.get('topic') or t.get('niche')}")
    _cast_stored(batch_id, log)                     # the character, drawn where this topic is filmed
    return card


# ── 5. concepts and scripts ─────────────────────────────────────────────────────
def _script_path(batch_id: str, index: int) -> Path:
    return sc.batch_dir(batch_id) / "scripts" / f"{int(index):02d}.json"


def _check_script(script) -> dict:
    """A script the runner can make a video of: beats with spoken lines (ValueError with a sentence otherwise)."""
    if not isinstance(script, dict):
        raise ValueError("That script is not readable.")
    beats = script.get("beats")
    if not isinstance(beats, list) or not beats:
        raise ValueError("The script has no beats.")
    clean = []
    for i, bt in enumerate(beats, 1):
        if not isinstance(bt, dict):
            continue
        line = _text(bt.get("line"), 1200)
        if not line and str((bt.get("shot") or {}).get("type") or "") != "card":
            continue
        bt = dict(bt)
        bt["i"] = len(clean) + 1
        bt["line"] = line
        if not isinstance(bt.get("shot"), dict):
            bt["shot"] = {"type": "talk"}
        if bt["shot"].get("type") not in sc.SHOT_TYPES:
            bt["shot"] = dict(bt["shot"], type="talk")
        clean.append(bt)
    if not any(b["line"] for b in clean):
        raise ValueError("The script has no spoken lines.")
    script = dict(script)
    script["beats"] = clean
    return script


def _hook_line(script: dict) -> str:
    h = script.get("hook") if isinstance(script.get("hook"), dict) else {}
    return str(h.get("verbal") or ((script.get("beats") or [{}])[0] or {}).get("line") or "")[:300]


def _formats() -> list:
    menu = _fn(_mod("shorts_brief"), "formats_menu")
    if menu is not None:
        try:
            rows = [r for r in (menu() or []) if isinstance(r, dict) and r.get("id")]
            if rows:
                return [{"id": str(r["id"]), "name": str(r.get("name") or r["id"]), "line": str(r.get("line") or "")[:200]}
                        for r in rows]
        except Exception:                                        # noqa: BLE001 - the library file below
            pass
    lib = sc.read_json(LIBRARY_FILE, {}) or {}
    rows = lib.get("formats") if isinstance(lib, dict) else None
    out = []
    for f in rows or []:
        if isinstance(f, dict) and f.get("id"):
            line = str(f.get("line") or f.get("summary") or f.get("one_line") or "")
            if not line and f.get("why"):
                line = re.split(r"(?<=[.!?])\s", str(f["why"]).strip(), 1)[0]      # its first sentence
            out.append({"id": str(f["id"]), "name": str(f.get("name") or f.get("label") or f["id"]),
                        "line": line[:200]})
    return out


def _format_name(fid: str) -> str:
    for f in _formats():
        if f["id"] == fid:
            return f["name"]
    return str(fid or "").replace("_", " ").capitalize()


def _write_one(batch_id: str, index: int, product: dict, persona: dict, settings: dict, log) -> dict:
    b = load(batch_id)
    c = dict(_concept(b, index))
    brief = _mod("shorts_brief")
    fn = _fn(brief, "write_script")
    if fn is not None:
        script = fn(product, persona, c, settings, log=log)
    elif _fn(brief, "write") is not None:
        script = brief.write(product, persona, settings, c, log=log)
    elif sc.dry():
        script = _dry_script(c, product, settings)
    else:
        raise RuntimeError("shorts_brief.py is missing — Frontier cannot write the scripts. Reinstall Frontier.")
    script = _check_script(script)
    script.setdefault("format_id", c.get("format_id", ""))
    script.setdefault("seconds_target", settings.get("seconds"))
    script.setdefault("language", settings.get("language"))
    sc.write_json(_script_path(batch_id, index), script)

    def fn2(b2):
        cc = _concept(b2, index)
        cc.update(script=f"scripts/{int(index):02d}.json", state="draft", error=None,
                  title=str(script.get("title") or cc.get("title") or ""), hook_line=_hook_line(script))
        if isinstance(script.get("hook"), dict):
            cc["hook"] = script["hook"]
    update(batch_id, fn2)
    return script


def _dry_script(c: dict, product: dict, settings: dict) -> dict:
    """DRY mode without shorts_brief: a tiny three-beat script."""
    name = product.get("name") or "this"
    return {"format_id": c.get("format_id") or "auto", "title": f"{name} — {c.get('angle') or 'quick tip'}",
            "language": settings.get("language", "English"), "seconds_target": settings.get("seconds", 30),
            "hook": {"verbal": f"Stop scrolling, look at {name}.", "on_screen": "Look at this"},
            "voice": {"speed": 1.05, "stability": 0.4},
            "beats": [{"i": 1, "role": "hook", "line": f"Stop scrolling, look at {name}.",
                       "shot": {"type": "talk", "framing": "close"}},
                      {"i": 2, "role": "product", "line": "It does one thing, and it does it well.",
                       "shot": {"type": "product", "framing": "macro"}},
                      {"i": 3, "role": "cta", "line": "The link is in my bio.", "shot": {"type": "talk"}}],
            "cta": {"spoken": "The link is in my bio.", "on_screen": "Link in bio"},
            "post": {"caption": f"{name} in 20 seconds.", "hashtags": ["#ad"], "disclosure": "#ad · AI-generated"}}


def plan(batch_id: str, settings: dict = None, log=None) -> list:
    """The Videos + Budget steps' "Write the scripts": N concepts (shorts_brief.plan_concepts), then a script for
    each. Videos of this batch already made keep their own folders; a new plan starts from fresh cards."""
    log = log or _print
    b = load(batch_id)
    if any(c.get("state") in ("queued", "rendering") for c in b.get("concepts") or []):
        raise ValueError("Some videos of this batch are still being made — wait for them, then write new scripts.")
    st = clean_settings(settings, b.get("settings"))
    product, persona = b.get("product") or {}, b.get("persona") or {}
    if not product:
        raise ValueError(NEED_SUBJECT if batch_mode(b) == "topic" else "Analyse the product first.")
    # the scripts are written FOR the cast character (its setting, persona lock and voice): without one they got a
    # generic "bright, tidy home kitchen" and no persona lock (the API answers 409 before this thread starts)
    if not has_character(batch_id, b):
        raise ValueError(NEED_CHARACTER)

    def fn0(b2):
        b2["settings"] = st
    update(batch_id, fn0)
    # a voice Frontier matched (never one the user picked) is matched again when the videos' language is not the
    # one it was matched for: a voice of that language reads it without a foreign accent
    pv = _clean_voice(persona.get("voice"))
    pvc = persona.get("voice_cast") if isinstance(persona.get("voice_cast"), dict) else {}
    if pv.get("auto") and pvc.get("lang") and pvc["lang"] != _lang_of(st.get("language")):
        try:
            persona = recast_voice(batch_id, log)
        except Exception as e:                                   # noqa: BLE001 - the old voice still reads it
            log(f"⚠ voice: no voice for {st.get('language')} was found ({_clean_err(e)}) — the character keeps "
                f"{pv.get('name') or 'its voice'}")
    ref = st.get("reference") or {}
    if ref.get("url") or ref.get("file"):
        return _plan_remake(batch_id, product, persona, st, log)
    brief = _mod("shorts_brief")
    fn = _fn(brief, "plan_concepts", "plan")
    if fn is not None:
        rows = fn(product, persona, st, log=log)
    elif sc.dry():
        rows = [{"format_id": "auto", "angle": f"angle {i + 1}"} for i in range(st["count"])]
        log("⚠ shorts_brief.py is not installed — DRY stand-in concepts")
    else:
        raise RuntimeError("shorts_brief.py is missing — Frontier cannot plan the videos. Reinstall Frontier.")
    concepts = []
    for r in [x for x in (rows or []) if isinstance(x, dict)][:st["count"]]:
        c = {k: v for k, v in r.items() if k not in ("script", "slug", "state", "uid")}
        c.update(index=len(concepts) + 1, uid=secrets.token_hex(4), format_id=str(r.get("format_id") or "auto"),
                 format_name=str(r.get("format_name") or _format_name(str(r.get("format_id") or "auto"))),
                 angle=_text(r.get("angle"), 600), script="", slug="", state="writing", error=None)
        if not isinstance(c.get("hook"), dict):
            c["hook"] = {"verbal": _text(r.get("hook"), 300)} if r.get("hook") else {}
        concepts.append(c)
    if not concepts:
        raise RuntimeError("No concepts came back — try again.")
    sdir = sc.batch_dir(batch_id) / "scripts"
    for old in sdir.glob("*.json") if sdir.is_dir() else []:
        old.unlink(missing_ok=True)

    def fn1(b2):
        b2["concepts"] = concepts
    update(batch_id, fn1)
    # the creative director's memory: one fingerprint per planned video, so the next batch of this product never
    # repeats one (a new plan of this batch replaces its old lines)
    remember = _fn(brief, "remember_concepts")
    if remember is not None:
        try:
            remember(product, concepts, batch_id, log=log)
        except Exception as e:                                   # noqa: BLE001 - a full disk never loses the plan
            log(f"⚠ concepts: the fingerprints were not stored ({_clean_err(e)[:120]})")
    log(f"scripts: {len(concepts)} concepts — writing each script")
    ok = 0
    for c in concepts:
        try:
            _write_one(batch_id, c["index"], product, persona, st, log)
            ok += 1
            log(f"scripts: {ok} of {len(concepts)} written")
        except BaseException as e:                               # noqa: BLE001 - one bad script never loses the rest
            msg = _clean_err(e)
            log(f"⚠ script {c['index']}: {msg}")

            def fe(b2, i=c["index"], m=msg):
                _concept(b2, i).update(state="error", error=m)
            update(batch_id, fe)
    if not ok:
        raise RuntimeError("No script could be written — see the log, then try again.")
    return load(batch_id).get("concepts") or []


def _plan_remake(batch_id: str, product: dict, persona: dict, st: dict, log) -> list:
    """The Videos step's "Copy a video": the reference fetched and read once (shorts_ref), one remake per video, each
    saved like an edited script (validated, claims-checked)."""
    SR = _mod("shorts_ref")
    if SR is None:
        raise RuntimeError("shorts_ref.py is missing — Frontier cannot copy a video. Reinstall Frontier.")
    pairs = SR.plan_remake(batch_id, product, persona, st, log)
    concepts = []
    for k, (c, _s) in enumerate(pairs, start=1):
        c = dict(c, index=k, uid=secrets.token_hex(4), script="", slug="", state="writing", error=None)
        concepts.append(c)
    sdir = sc.batch_dir(batch_id) / "scripts"
    for old in sdir.glob("*.json") if sdir.is_dir() else []:
        old.unlink(missing_ok=True)
    sdir.mkdir(parents=True, exist_ok=True)

    def fn1(b2):
        b2["concepts"] = concepts
    update(batch_id, fn1)
    ok = 0
    for c, (_c, script) in zip(concepts, pairs):
        try:
            write(batch_id, c["index"], script=script, log=log)
            ok += 1
            log(f"scripts: remake {ok} of {len(concepts)} written and claims-checked")
        except BaseException as e:                               # noqa: BLE001 - one bad script never loses the rest
            msg = _clean_err(e)
            log(f"⚠ remake {c['index']}: {msg}")

            def fe(b2, i=c["index"], m=msg):
                _concept(b2, i).update(state="error", error=m)
            update(batch_id, fe)
    if not ok:
        raise RuntimeError("No remake could be written — see the log, then try again.")
    return load(batch_id).get("concepts") or []


def write(batch_id: str, index: int, script: dict = None, regenerate: bool = False, remove: bool = False,
          log=None) -> dict:
    """One card of the Scripts step: your edits saved (and linted), the script written again, or the card removed."""
    log = log or _print
    b = load(batch_id)
    c = _concept(b, index)
    if c.get("state") in ("queued", "rendering"):
        raise ValueError("This video is being made right now — wait for it to finish.")
    if remove:
        def fr(b2):
            b2["concepts"] = [x for x in b2.get("concepts") or [] if int(x.get("index") or 0) != int(index)]
        update(batch_id, fr)
        _script_path(batch_id, index).unlink(missing_ok=True)
        return {"index": int(index), "removed": True}
    if regenerate:
        _write_one(batch_id, index, b.get("product") or {}, b.get("persona") or {},
                   clean_settings({}, b.get("settings")), log)
        return _concept(load(batch_id), index)
    script = _check_script(script)
    brief = _mod("shorts_brief")
    lint = _fn(brief, "lint_script", "lint")
    if lint is not None:
        try:
            # the batch's settings and character too: without them the linter puts "#ad" back into a disclosure the
            # user switched off (settings.ad_label) and judges the lines without the persona
            res = _call(lint, script, b.get("product") or {}, log=log, persona=b.get("persona") or None,
                        settings=clean_settings({}, b.get("settings")))
            if isinstance(res, dict) and isinstance(res.get("rewritten"), dict):
                script = _check_script(res["rewritten"])
                script.setdefault("linter", {})["flags"] = res.get("flags") or []
                if res.get("remaining"):
                    script["linter"]["remaining"] = res["remaining"]
            elif isinstance(res, dict) and isinstance(res.get("beats"), list):
                script = _check_script(res)
        except BaseException as e:                               # noqa: BLE001 - the user's words are kept anyway
            log(f"⚠ the claims check could not run ({_clean_err(e)[:120]}) — saved as written")
    sc.write_json(_script_path(batch_id, index), script)

    def fn(b2):
        cc = _concept(b2, index)
        cc.update(script=f"scripts/{int(index):02d}.json", state="draft", error=None, edited=True,
                  title=str(script.get("title") or cc.get("title") or ""), hook_line=_hook_line(script))
    update(batch_id, fn)
    return _concept(load(batch_id), index)


# ── 6. the queue ────────────────────────────────────────────────────────────────
def _slug_for(b: dict, c: dict) -> str:
    """The video's folder name: product + number + format, unique across every Frontier video. A folder that holds
    THIS card's earlier run is reused (resumable); anyone else's gets a -2, -3 …"""
    mv = _mv()
    if c.get("slug"):
        j = mv.find_job(c["slug"])
        if j is None or (sc.read_json(j / "run_spec.json", {}) or {}).get("uid") == c.get("uid"):
            return c["slug"]
    name = (b.get("product") or {}).get("name") or "product"
    base = mv.slugify(f"{name} {int(c['index']):02d} {c.get('format_id') or 'short'}")
    for k in range(1, 100):
        slug = base if k == 1 else f"{base[:54].rstrip('-')}-{k}"
        j = mv.find_job(slug)
        if j is None:
            return slug
        rs = sc.read_json(j / "run_spec.json", {}) or {}
        if rs.get("kind") == "shorts" and rs.get("uid") == c.get("uid"):
            return slug
    raise RuntimeError("Frontier found no free folder name for this video.")


def _usd(x: float) -> str:
    return ("−$" if x < 0 else "$") + f"{abs(x):.2f}"


KIE_CREDIT_URL = "https://api.kie.ai/api/v1/chat/credit"
KIE_MIN_CREDITS = 10.0               # ≈ $0.05: under it kie.ai cannot draw one picture (Nano Banana 2.1 = 6 credits)


def _picture_wallets_empty() -> str:
    """A sentence when every picture service this computer has a key for is out of credit (kie.ai, WaveSpeed), else
    "". Every short draws pictures (its keyframes): 10-22 both wallets were empty and the video could only fail after
    its voice was paid. A service whose balance cannot be read counts as able to pay."""
    out, ok = [], False
    kie = (os.environ.get("KIE_API_KEY") or "").strip()
    if kie:
        try:
            import requests
            d = requests.get(KIE_CREDIT_URL, headers={"Authorization": f"Bearer {kie}"}, timeout=8).json()
            credits = float(d.get("data")) if int(d.get("code") or 0) == 200 else None
        except Exception:                                        # noqa: BLE001 - unknown: it may pay
            credits = None
        if credits is None or credits >= KIE_MIN_CREDITS:
            ok = True
        else:
            out.append(f"kie.ai {_usd(credits * 0.005)}")
    if (os.environ.get("WAVESPEED_API_KEY") or "").strip():
        try:
            import wavespeed
            bal = float(wavespeed.balance())
        except Exception:                                        # noqa: BLE001
            bal = None
        if bal is None or bal >= float(os.environ.get("WAVESPEED_RESERVE_USD") or 0.5):
            ok = True
        else:
            out.append(f"WaveSpeed {_usd(bal)}")
    if ok or not out:
        return ""
    return (f"No picture service has credit to draw this short ({', '.join(out)} left) — top one up in Models & Keys, "
            "then make it again. Nothing was paid.")


def preflight(tier: str = "standard", dry=None, talk_engine: str = "standard") -> list:
    """What stops a short from being made on this computer right now, as sentences for the page ([] = nothing).
    Asked before a video is queued and again before its voice is paid for: with no service that can draw the
    talking presenter, or no picture service with credit (10-22), every video would pay for its voice and then stop."""
    if sc.dry(dry):
        return []
    if talk_engine == "flow":
        if not (os.environ.get("KIE_API_KEY") or "").strip():
            return ["The Flow presenter needs kie.ai (Veo 3.1) — add KIE_API_KEY in Models & Keys."]
    else:
        SH = _mod("shorts_shots")
        if SH is not None and callable(getattr(SH, "available", None)) and callable(getattr(SH, "tiers", None)):
            try:
                t = SH.tiers().get(tier) or SH.tiers().get("standard") or {}
                talk = [e for e in (t.get("talk") or []) if e != "@talk" and SH.available(e)]
            except Exception:                                    # noqa: BLE001 - never blocks on its own bug
                talk = ["?"]
            if not talk:
                return ["No service can draw the talking presenter — connect HeyGen in Models & Keys (or add "
                        "WAVESPEED_API_KEY or KIE_API_KEY for the fallbacks)."]
        # (an older camera department names what is missing itself)
    broke = _picture_wallets_empty()
    return [broke] if broke else []


CAP_HEADROOM = 1.5          # no cap of your own: the tier's estimate for THIS script × this, so the tier is what decides


def cap_usd(settings: dict, est: dict = None) -> float:
    """The per-video budget the guard keeps to: the user's cap, else the tier's estimate with headroom (the guard
    itself allows budget × 1.25 before it downgrades a shot)."""
    bud = (settings or {}).get("budget") or {}
    cap = float(bud.get("usd_per_video") or 0)
    if cap > 0:
        return round(cap, 2)
    est = est or estimate(settings)
    return round(max(0.5, float(est.get("per_video_usd") or 0) * CAP_HEADROOM), 2)


def enqueue(batch_id: str, indexes=None, submit=None, busy=None) -> list:
    """One queue spec per chosen card (all drafts when indexes is None): the video's folder is made and filled
    (title.txt, style.txt, script.json, run_spec.json), then submit(spec) puts it in the app's queue.
    busy(slug) -> bool: the app's queue says this video is already waiting or rendering (it is left out)."""
    b = load(batch_id)
    if not has_character(batch_id, b):
        raise ValueError(NEED_CHARACTER)
    persona = b.get("persona") or {}
    st = clean_settings({}, b.get("settings"))
    want = None if indexes is None else {int(i) for i in indexes}
    picked = [c for c in b.get("concepts") or []
              if (want is None and c.get("state") in ("draft", "error") and c.get("script"))
              or (want is not None and int(c.get("index") or 0) in want)]
    if not picked:
        raise ValueError("No scripts to make — write the scripts first.")
    # every chosen script is checked BEFORE any folder is made or any card marked queued: a bad one further down
    # the list must not leave the cards before it "queued" with nothing in the app's queue
    scripts = {}
    for c in picked:
        if busy is not None and c.get("slug") and busy(c["slug"]):
            continue
        script = sc.read_json(_script_path(batch_id, c["index"]))
        if not isinstance(script, dict):
            raise ValueError(f"Video #{c['index']} has no script yet — write it first.")
        try:
            scripts[int(c["index"])] = _check_script(script)
        except ValueError as e:
            raise ValueError(f"Video #{c['index']}: {e}") from e
    specs = []
    for c in picked:
        script = scripts.get(int(c["index"]))
        if script is None:                               # already waiting or rendering in the app's queue
            continue
        # a reach video is written for 30-45 s whatever the batch length: its own target is its length (and its cap)
        try:
            secs = int(float(script.get("seconds_target") or st["seconds"]))
        except (TypeError, ValueError):
            secs = int(st["seconds"])
        st_v = dict(st, seconds=secs) if secs != int(st["seconds"]) else st
        cap = cap_usd(st_v, estimate(st_v, script))      # this script's own mix of shots at the tier
        slug = _slug_for(b, c)
        job = sc.work_dir(slug)
        job.mkdir(parents=True, exist_ok=True)
        title = re.sub(r"\s+", " ", str(script.get("title") or c.get("title") or "").strip())[:120] or \
            f"{(b.get('product') or {}).get('name') or 'Short'} #{c['index']}"
        old = sc.read_json(job / "script.json")
        if isinstance(old, dict) and old != script:
            (job / "script.prev.json").write_text(json.dumps(old, indent=1, ensure_ascii=False), encoding="utf-8")
        sc.write_json(job / "script.json", script)
        (job / "title.txt").write_text(f"{title}\n{secs} seconds\n", encoding="utf-8")
        (job / "style.txt").write_text(sc.STYLE + "\n", encoding="utf-8")
        budget = {"tier": st["budget"]["tier"], "usd_per_video": cap}
        rs = {"kind": "shorts", "batch": batch_id, "index": int(c["index"]), "uid": c.get("uid"), "title": title,
              "style": sc.STYLE, "aspect": sc.ASPECT, "seconds": secs, "budget": budget, "settings": st,
              "persona": persona, "format_id": c.get("format_id"), "queued": _now()}
        sc.write_json(job / "run_spec.json", rs)
        specs.append({"kind": "shorts", "slug": slug, "title": title, "batch": batch_id, "index": int(c["index"]),
                      "uid": c.get("uid"), "budget": budget, "aspect": sc.ASPECT, "seconds": secs, "style": sc.STYLE,
                      "steps": ["video"], "minutes": round(secs / 60.0, 2), "force": False})

        def fn(b2, i=c["index"], s=slug):
            _concept(b2, i).update(state="queued", slug=s, error=None, note=None, queued=_now())
        update(batch_id, fn)
    if submit is not None:
        for spec in specs:
            submit(spec)
    return specs


def _set_concept(batch_id: str, index, **kv) -> None:
    if not batch_id or index is None:
        return

    def fn(b):
        try:
            _concept(b, int(index)).update(kv)
        except KeyError:
            pass
    try:
        update(batch_id, fn)
    except (KeyError, ValueError, OSError):
        pass


# ── 7. one video ────────────────────────────────────────────────────────────────
_TAG = re.compile(r"\[[^\[\]\n]{1,60}\]")


def _strip_tags(text: str) -> str:
    """v4 audio tags ([excited], [laughs softly]) out — for a voice that would read them aloud."""
    return re.sub(r"\s{2,}", " ", _TAG.sub(" ", text or "")).strip()


def _drop_tag_words(words: list) -> list:
    """The word clock without audio tags: ElevenLabs times a tag's characters like any word."""
    out, inside, held = [], False, []
    for w in words:
        t = str(w.get("w") or "")
        if inside or t.startswith("["):
            if "]" not in t:                         # "[laughs" … "softly]": the tag goes on
                held.append(w)
                inside = True
                if len(held) > 8:                    # a stray "[" that never closes is no tag: keep its words
                    out += [x for x in held if str(x.get("w") or "")]
                    held, inside = [], False
                continue
            held, inside = [], False
            # a tag glued to its word ("[excited]Stop.") keeps the word: only the tag's own part is dropped
            t = re.sub(r"^[^\]]*\]", "", t)
            t = _TAG.sub("", t).strip()
            if not t.strip(".,!?;:…-"):
                continue
            w = dict(w, w=t)
        if t:
            out.append(w)
    return out + [x for x in held if str(x.get("w") or "")]      # a "[" left open at the very end: words, not a tag


def spoken_text(script: dict) -> str:
    return " ".join(str(b.get("line") or "").strip() for b in script.get("beats") or [] if str(b.get("line") or "").strip())


def _dry_voice(text: str, mp3: Path, srt: Path) -> None:
    """A stand-in voice: a quiet tone as long as the words would take, and a one-word-per-cue SRT at that pace."""
    mv = _mv()
    t, cues = 0.15, []
    for w in text.split():
        d = max(0.18, min(0.7, 0.12 + 0.045 * len(w)))
        cues.append((w, t, t + d))
        t += d + 0.04
        if re.search(r"[.!?]$", w):
            t += 0.25
    total = t + 0.3
    sc._ff(["-f", "lavfi", "-i", f"sine=frequency=165:sample_rate=44100:duration={total:.3f}",
            "-af", "volume=0.06", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "128k", str(mp3)], timeout=60)
    srt.write_text("".join(f"{n}\n{mv._srt_ts(a)} --> {mv._srt_ts(b)}\n{w}\n\n" for n, (w, a, b) in enumerate(cues, 1)),
                   encoding="utf-8")


def _voice(job: Path, script: dict, persona: dict, ledger, log, dry: bool, force: bool = False) -> dict:
    """voice.mp3 + subs.srt + words.json for the whole script, made once per text + voice + settings.
    Eleven v4 straight from ElevenLabs (with timestamps) when ELEVENLABS_API_KEY is set, else the next voice service
    that has a key (make_video._tts_one) — the audio tags are taken out for those, they would be read aloud."""
    mv = _mv()
    raw = spoken_text(script)
    v = persona.get("voice") or {}
    provider = str(v.get("provider") or "elevenlabs").lower()
    vid = str(v.get("voice_id") or "").strip()
    try:
        import voices
        eid = voices._eleven_id(vid) if provider in ("elevenlabs", "ai33", "ai84", "algrow") else ""
        if provider == "wavespeed":
            # a WaveSpeed preset ("Bella") is an ElevenLabs preset voice: with ELEVENLABS_API_KEY it is read by
            # ElevenLabs itself (v4), by its ElevenLabs id
            eid = next((str(x.get("eleven_id") or "") for x in voices.presets() if x.get("id") == vid), "") or \
                voices._eleven_id(vid)
    except Exception:                                            # noqa: BLE001
        eid = vid if re.fullmatch(r"[A-Za-z0-9]{18,24}", vid) else ""
    model = (os.environ.get("ELEVENLABS_MODEL") or "eleven_v4").strip()
    use_eleven = bool((os.environ.get("ELEVENLABS_API_KEY") or "").strip()) and bool(eid) and not dry
    # Eleven v4 through OpenRouter (Robin 10-14: "use OpenRouter for ElevenLabs"): the same model and the same voice by
    # its ID; chosen with FRONTIER_SHORTS_VOICE_VIA=openrouter, or when ElevenLabs itself refuses (no credits left,
    # below). Without an ElevenLabs key the machine's voice service reads it as before (OpenRouter when that is the
    # pick). OpenRouter has no voice changer: Flow's one-voice step still needs ElevenLabs itself.
    or_ok = bool(eid) and not dry and _openrouter_ok()
    use_or = or_ok and _env_get("FRONTIER_SHORTS_VOICE_VIA").lower() == "openrouter"
    if use_or:
        use_eleven = False
    tags = (use_eleven or use_or) and bool(re.match(r"eleven_v[3-9]", model))
    text = raw if tags else _strip_tags(raw)
    vs = {}
    sv = script.get("voice") if isinstance(script.get("voice"), dict) else {}
    for k in ("speed", "stability", "similarity", "style"):
        if isinstance(sv.get(k), (int, float)) and not isinstance(sv.get(k), bool):
            vs[k] = float(sv[k])
    # what ElevenLabs is asked for (shorts_voice, measured on v4 10-12): stability ≤ 0.5 + similarity 0.75 and
    # nothing else (v4 ignores speed and style), [warmly]/[softly] left out, one sigh/laugh at most. The cache key
    # below stays on the script's own text and settings, so a voice made before is never paid for again.
    SV = _mod("shorts_voice") if (use_eleven or use_or) else None
    send_text, send_vs, extra, dropped = text, vs, {}, []
    if SV is not None:
        send_vs = SV.v4_settings(sv, model)
        extra = SV.extra_body(sv)
        if tags:
            send_text, dropped = SV.tidy_tags(text)
    if dry:
        engine = "dry"
    elif use_eleven:
        engine = f"elevenlabs:{model}"
    elif use_or:
        engine = OR_ENGINE
    else:
        engine = f"fallback:{provider}"

    def vkey(e):
        return hashlib.sha1(json.dumps([text, e, vid, vs if e.startswith("elevenlabs") else {}],
                                       ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    key = vkey(engine)
    # the same words in the same voice from ElevenLabs or through OpenRouter: either one is this voice (no re-voicing
    # when the route changes)
    same = {key} | ({vkey(f"elevenlabs:{model}"), vkey(OR_ENGINE)} if (use_eleven or use_or) else set())
    mp3, srt, meta_f = job / "voice.mp3", job / "subs.srt", job / "voice.json"
    meta = sc.read_json(meta_f, {}) or {}
    if not force and mp3.is_file() and srt.is_file() and meta.get("key") in same:
        if not (job / "words.json").is_file():
            sc.write_json(job / "words.json", _drop_tag_words(sc.words_from_srt(srt)))
        if sc.load_words(job):
            log(f"cached: voice.mp3 ({meta.get('seconds', 0):.1f} s, {meta.get('engine')})")
            return dict(meta, changed=False)
    if not text:
        raise RuntimeError("The script has no words to speak.")
    tmp_mp3, tmp_srt = job / "voice.rec.mp3", job / "subs.rec.srt"
    for p in (tmp_mp3, tmp_srt):
        p.unlink(missing_ok=True)
    chars = len(text)
    if dry:
        log(f"voice: DRY stand-in for {len(text.split())} words")
        _dry_voice(text, tmp_mp3, tmp_srt)
        usd = 0.0
    elif use_eleven:
        chars = len(send_text)
        log(f"voice: ElevenLabs {model} · {v.get('name') or eid} · {chars} characters"
            + "".join(f" · {k} {x}" for k, x in send_vs.items()))
        if dropped:
            log(f"voice: {' '.join(dropped)} left out — {'they make' if len(dropped) > 1 else 'it makes'} Eleven v4 "
                "read like a presenter, not a person (one sigh or laugh a video at most)")
        # the v4 settings only when this make_video takes them — asked of the signature, never by retrying on a
        # TypeError: one raised AFTER ElevenLabs answered (a malformed reply) would pay for the voice twice
        import inspect
        try:
            params = inspect.signature(mv._eleven_tts_one).parameters
        except (TypeError, ValueError):
            params = {}
        kw = {}
        if "settings" in params:
            kw["settings"] = send_vs or None
        if "extra" in params and extra:
            kw["extra"] = extra
        slot = SV.ELEVEN_SLOTS if SV is not None else threading.BoundedSemaphore(1)
        try:
            with slot:                           # the direct key takes 3 requests at once, library searches included
                mv._eleven_tts_one(send_text, tmp_mp3, tmp_srt, eid, **kw)
            usd = chars / 1000.0 * ELEVEN_USD_PER_1K
        except RuntimeError as e:
            if not (or_ok and _eleven_refused(e)):
                raise
            log(f"voice: ElevenLabs refused it ({_clean_err(e)[:90]}) — Eleven v4 through OpenRouter reads it, "
                f"same voice")
            _voice_openrouter(send_text, eid, tmp_mp3, tmp_srt, log, str(persona.get("gender") or ""))
            engine, key, usd = OR_ENGINE, vkey(OR_ENGINE), len(send_text) * _or_per_char()
    elif use_or:
        chars = len(send_text)
        log(f"voice: Eleven v4 through OpenRouter · {v.get('name') or eid} · {chars} characters")
        _voice_openrouter(send_text, eid, tmp_mp3, tmp_srt, log, str(persona.get("gender") or ""))
        usd = chars * _or_per_char()
    else:
        why = "no ELEVENLABS_API_KEY in .env" if eid else "the voice is not an ElevenLabs voice"
        st = "shorts"
        # an ElevenLabs voice by its labelled id: Algrow takes it bare (_tts_one strips the label), ai33 wants it
        # labelled — so a WaveSpeed preset or a bare Algrow id still speaks on whichever service is there
        mv.STYLE_VOICE[st] = ("elevenlabs_" + eid) if eid else vid
        if provider in ("ai33", "ai84", "algrow", "wavespeed"):
            mv.STYLE_VOICE_PROVIDER[st] = provider
        else:
            mv.STYLE_VOICE_PROVIDER.pop(st, None)
        reader = mv._voice_provider(st)
        log(f"voice: {why} — {reader} reads it (Eleven v4 needs ELEVENLABS_API_KEY)")
        try:
            if reader == "wavespeed":
                ws_voice = vid if provider == "wavespeed" else eid
                if not ws_voice:                # a MiniMax / cloned voice WaveSpeed cannot speak: a preset of that sex
                    ws_voice = str(default_voice(str(persona.get("gender") or "")).get("voice_id") or "")
                    log(f"⚠ voice: WaveSpeed cannot speak {v.get('name') or vid or 'this voice'} — a preset voice reads it")
                _voice_wavespeed(job, key, text, ws_voice, vs, tmp_mp3, tmp_srt)
            elif reader == "local":         # the free local voice: a narrator of the persona's sex in the short's
                import local_voice          # language (Kokoro has its own voices, not the persona's ElevenLabs one)
                code = _lang_of(script.get("language") or "English")
                if not local_voice.lang_ok(code):
                    raise RuntimeError(f"the local voice does not read {script.get('language') or code} — pick a "
                                       f"voice service with a key in Models & Keys → Voice")
                lvid = local_voice.narrator(code, str(persona.get("gender") or (v.get("gender") or "")))
                was = dict(mv._RUN_LANG)
                mv._RUN_LANG["code"] = code
                try:
                    mv._tts_one(text, tmp_mp3, tmp_srt, lvid, style=st)
                finally:
                    mv._RUN_LANG.clear()
                    mv._RUN_LANG.update(was)
            else:
                mv._tts_one(text, tmp_mp3, tmp_srt, mv.STYLE_VOICE[st], style=st)
        except SystemExit as e:                                  # the ai33 path sys.exits on a bad answer
            raise RuntimeError(f"the voice service stopped: {_clean_err(e)}")
        try:
            import voices
            per_min = float(voices.per_min(mv._voice_provider(st)))   # (0 for the free local voice, kept as 0)
        except Exception:                                        # noqa: BLE001
            per_min = 0.01
        usd = per_min * sc.duration(tmp_mp3) / 60.0
    if not tmp_mp3.is_file() or sc.duration(tmp_mp3) < 0.5:
        raise RuntimeError("The voice came back empty — try again.")
    if not tmp_srt.is_file():
        raise RuntimeError("The voice came back without word timings — try again.")
    tmp_mp3.replace(mp3)
    tmp_srt.replace(srt)
    words = _drop_tag_words(sc.words_from_srt(srt))
    if not words:
        raise RuntimeError("The voice's word timings are empty — try again.")
    # the sentence and clause edges re-read from the voice itself (Robin 10-16: the aligner put a sentence's first
    # word up to 0.25 s late, the cut came after it and the word was heard on the shot before) — the shots are timed
    # on this clock
    try:
        words = sc.refine_edges(words, *sc.pcm(mp3))
    except Exception as e:                                       # noqa: BLE001 - the aligner's clock still works
        log(f"voice: note — the pauses could not be read from the voice ({str(e)[:80]})")
    sc.write_json(job / "words.json", words)
    seconds = sc.duration(mp3)
    if usd:
        ledger.add("voice", engine, chars, "chars", usd, measured=False)
    meta = {"key": key, "engine": engine, "provider": provider, "voice_id": vid, "name": v.get("name", ""),
            "chars": chars, "words": len(words), "seconds": round(seconds, 2), "tags": tags, "settings": vs,
            "usd": round(usd, 4), "at": _now()}
    if use_eleven or use_or:
        meta["sent"] = {"settings": send_vs, "dropped_tags": dropped, **extra,
                        "delivery": str(getattr(SV, "DELIVERY", "") or "")}
    sc.write_json(meta_f, meta)
    target = float(script.get("seconds_target") or 0)
    log(f"voice: {seconds:.1f} s, {len(words)} words" + (f" (target {target:.0f} s)" if target else ""))
    if target and seconds > target * 1.35:
        log(f"⚠ voice: {seconds:.0f} s is well over the {target:.0f} s asked for — shorten the script for a tighter cut")
    _invalidate_after_voice(job, log)
    return dict(meta, changed=True)


OR_ENGINE = "openrouter:eleven-v4"
OR_USD_PER_CHAR = 0.00008                # OpenRouter's list price for elevenlabs/eleven-v4 (2026-10-24; was $0.04/1k)


def _or_per_char() -> float:
    """USD per character on the OpenRouter model in use (v4 or v4 Turbo, voices_openrouter.MODELS)."""
    try:
        import voices_openrouter as vor
        return float(vor.MODELS.get(vor.model(), OR_USD_PER_CHAR))
    except Exception:                                            # noqa: BLE001
        return OR_USD_PER_CHAR


def _env_get(name: str) -> str:
    v = os.environ.get(name)
    if v is None:
        try:
            import features
            v = features._env().get(name)
        except Exception:                                        # noqa: BLE001
            v = None
    return str(v or "").strip()


def _openrouter_ok() -> bool:
    try:
        import voices_openrouter
        return bool(voices_openrouter.available())
    except Exception:                                            # noqa: BLE001
        return False


def _eleven_refused(e) -> bool:
    """ElevenLabs said no for a reason OpenRouter does not share: no credits left, the plan, the key."""
    s = str(e).lower()
    return any(k in s for k in ("quota", "credits", "http 401", "http 402", "http 403", "exceeds", "payment"))


def _voice_openrouter(text: str, voice_id: str, mp3: Path, srt: Path, log, gender: str = "") -> None:
    """Eleven v4 through OpenRouter in the character's own ElevenLabs voice (by its ID); the word timings come from a
    whisper pass (make_video's path) — OpenRouter sends no timings. A voice OpenRouter does not know reads in a
    premade voice of the character's sex (never the module's one default for everyone)."""
    import voices_openrouter as vor
    mv = _mv()
    v = vor.voice_name(voice_id, default="") or voice_id
    if v not in vor.NAMES:
        try:
            vor._post("Hi.", v, timeout=60, tries=1)
        except vor.SpeechError as e:
            if "unknown voice" in str(e).lower():
                v = "sarah" if str(gender or "").lower().startswith(("f", "w")) else "brian"
                log(f"⚠ voice: OpenRouter does not know this ElevenLabs voice — {v} reads it")
    voice_id = v
    try:
        vor.tts_block(mv, text, mp3, srt, voice=voice_id)
    except vor.SpeechError as e:
        raise RuntimeError(f"OpenRouter could not read the voice: {str(e)[:200]}") from None
    # one cue per word on the times whisper heard, like ElevenLabs' own timings (the 9-word cues spread the words
    # evenly — FIRE cues and captions landed up to 0.3 s off)
    heard = (vor._HEARD.get(str(mp3)) or (None,))[0]
    if heard:
        body = vor.srt_from_words(mv, text, heard, max_words=1)
        if body:
            srt.write_text(body, encoding="utf-8")


def _voice_wavespeed(job: Path, key: str, text: str, voice: str, vs: dict, mp3: Path, srt: Path) -> None:
    """The voice through ElevenLabs on WaveSpeed (wavespeed.voiceover — what long form uses for a WaveSpeed voice;
    make_video._tts_one has no WaveSpeed route and would hand the text to ai33). Its parts are kept in a folder named
    after this voice's key until the whole voice is there, so a retry after a failure pays only for missing parts."""
    import wavespeed
    mv = _mv()
    wdir = job / f"_voice_ws_{key}"
    wdir.mkdir(parents=True, exist_ok=True)
    for name in ("audio.mp3", "subs.srt"):                       # a whole voice is only trusted when just made
        (wdir / name).unlink(missing_ok=True)
    cfg = {"voice_id": voice or "Brian", "model": "elevenlabs/eleven-v3/timing"}
    if "stability" in vs:
        cfg["stability"] = vs["stability"]
    if "similarity" in vs:
        cfg["similarity"] = vs["similarity"]
    a, s = wavespeed.voiceover(mv, text, wdir, cfg, False)
    Path(a).replace(mp3)
    Path(s).replace(srt)
    shutil.rmtree(wdir, ignore_errors=True)


def _invalidate_after_voice(job: Path, log) -> None:
    """A new voice moves every cut: the shot plan is planned again (its clips stay for shorts_shots' own cache to
    reuse what still fits) and the finished files are made again."""
    if (job / "shots.json").is_file():
        (job / "shots.json").replace(job / "shots.prev.json")
    for name in ("video.mp4", "ad_cut.mp4", "teaser.mp4", "poster.jpg"):
        (job / name).unlink(missing_ok=True)
    st = sc.read_json(job / "_core.json", {}) or {}
    st.pop("edit_key", None)
    sc.write_json(job / "_core.json", st)


def beat_times(script: dict, words: list, total: float) -> list:
    """[(t0, t1)] per beat on the voice track: the beats' words walked along the word clock, so a cut sits on the
    first word of a sentence and the last beat runs to the end of the audio."""
    beats = script.get("beats") or []
    toks = [len(_strip_tags(str(b.get("line") or "")).split()) for b in beats]
    out, i, n = [], 0, len(words)
    for k, cnt in enumerate(toks):
        if not cnt or i >= n:
            t = words[min(i, n - 1)]["t1"] if n else 0.0
            out.append([t, t])
            continue
        j = min(n, i + cnt)
        out.append([float(words[i]["t0"]), float(words[j - 1]["t1"])])
        i = j
    if out:
        out[0][0] = 0.0
        for k in range(1, len(out)):
            out[k - 1][1] = max(out[k - 1][0], out[k][0])          # no gap between beats: the next starts the cut
        out[-1][1] = max(out[-1][0], float(total or out[-1][1]))
    return [(round(a, 3), round(b, 3)) for a, b in out]


# The camera department (shorts_shots) and the editor (shorts_edit) are separate modules; CORE only calls them in
# order and hands over the files. When one is missing, DRY mode cuts a stand-in video so the chain stays testable;
# a real run says the module is missing instead of shipping a stand-in.
def _local_shots(job: Path, script: dict, words: list, persona_img: Path, packshot: Path, log) -> list:
    """DRY mode without shorts_shots: one shot per beat on the word clock — the master for a speaking beat, the
    packshot for a product beat, a labelled card otherwise — each as a slow push of its keyframe."""
    total = sc.duration(job / "voice.mp3")
    times = beat_times(script, words, total)
    (job / "shots").mkdir(parents=True, exist_ok=True)
    shots = []
    for bt, (t0, t1) in zip(script.get("beats") or [], times):
        if t1 - t0 < 0.05:
            continue
        sh = sc.new_shot(len(shots) + 1, bt, t0, t1)
        kf = job / "shots" / f"{sh['n']:02d}.jpg"
        if sh["type"] == "product" and packshot and packshot.is_file():
            _to_master(packshot, kf)
        elif sh["type"] in sc.SPEAKING and persona_img and persona_img.is_file():
            shutil.copyfile(persona_img, kf)
        else:
            sc.stand_in_image(kf, f"{sh['type'].upper()} · {sh['line'][:80]}")
        clip = job / "shots" / f"{sh['n']:02d}.mp4"
        sc.stand_in_clip(clip, t1 - t0, sh["line"], image=kf)
        sh.update(keyframe=f"shots/{kf.name}", clip=f"shots/{clip.name}", status="done",
                  engine={"id": "dry", "kind": "local"})
        shots.append(sh)
    sc.save_shots(job, shots)
    log(f"shots: {len(shots)} DRY stand-in shots")
    return shots


def _local_edit(job: Path, shots: list, log) -> Path:
    """Stand-in edit (DRY only): the clips in order at 1080x1920/30 fps under the voice."""
    args, parts = [], []
    for k, sh in enumerate(shots):
        args += ["-i", str(job / sh["clip"])]
        d = max(0.05, float(sh["t1"]) - float(sh["t0"]))
        parts.append(f"[{k}:v]scale={sc.W}:{sc.H}:force_original_aspect_ratio=increase,crop={sc.W}:{sc.H},"
                     f"fps={sc.FPS},setsar=1,format=yuv420p,trim=duration={d:.3f},setpts=PTS-STARTPTS[v{k}]")
    n = len(shots)
    args += ["-i", str(job / "voice.mp3")]
    fc = ";".join(parts) + ";" + "".join(f"[v{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=0[v]"
    tmp = job / "video.edit.mp4"
    sc._ff(args + ["-filter_complex", fc, "-map", "[v]", "-map", f"{n}:a", "-c:v", "libx264", "-preset", "veryfast",
                   "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest",
                   "-movflags", "+faststart", str(tmp)], timeout=600)
    tmp.replace(job / "video.mp4")
    log("edit: DRY stand-in cut (shorts_edit.py is not installed)")
    return job / "video.mp4"


def _local_exports(job: Path, script: dict, settings: dict, log) -> dict:
    out = {}
    master = job / "video.mp4"
    dur = sc.duration(master)
    want = settings.get("exports") or list(EXPORTS)
    for name, secs in (("ad_cut", 30.0), ("teaser", 15.0)):
        if name in want:
            dest = job / f"{name}.mp4"
            sc._ff(["-i", str(master), "-t", f"{min(dur, secs):.3f}", "-c", "copy", "-movflags", "+faststart",
                    str(dest)], timeout=300)
            out[name] = dest
    poster = job / "poster.jpg"
    sc._ff(["-i", str(master), "-frames:v", "1", "-q:v", "3", str(poster)], timeout=120)
    out["poster"] = poster
    out["post"] = _write_post(job, script, settings)
    log("exports: DRY stand-ins (first seconds of the master)")
    return out


def _write_post(job: Path, script: dict, settings: dict) -> Path:
    """post.txt — caption, hashtags, disclosure — when the editor did not write one."""
    dest = job / "post.txt"
    if dest.is_file() and dest.stat().st_size:
        return dest
    post = script.get("post") if isinstance(script.get("post"), dict) else {}
    tags = " ".join(str(t) if str(t).startswith("#") else f"#{t}" for t in (post.get("hashtags") or []) if str(t).strip())
    disc = str(post.get("disclosure") or "").strip()
    if not disc:
        kind = str(((settings or {}).get("cta") or {}).get("kind") or "")
        disc = ("#ad · " if kind in ("shop", "url") else "") + "AI-generated"
    body = "\n\n".join(x for x in (str(post.get("caption") or script.get("title") or "").strip(), tags, disc) if x)
    dest.write_text(body + "\n", encoding="utf-8")
    return dest


def _call(fn, *args, **kw):
    """Call a sibling module's function with the keyword arguments it takes (older builds take fewer)."""
    import inspect
    try:
        sig = inspect.signature(fn)
        if not any(p.kind == p.VAR_KEYWORD for p in sig.parameters.values()):
            kw = {k: v for k, v in kw.items() if k in sig.parameters}
    except (TypeError, ValueError):
        pass
    return fn(*args, **kw)


def _call_named(fn, pool: dict):
    """Call fn with every parameter it names taken from `pool` by name — the modules hand each other files, and their
    argument order is theirs. A required parameter the pool does not have is a clear error, not a wrong value."""
    import inspect
    sig = inspect.signature(fn)
    kw = {}
    for name, prm in sig.parameters.items():
        if prm.kind in (prm.VAR_POSITIONAL, prm.VAR_KEYWORD):
            continue
        if name in pool:
            kw[name] = pool[name]
        elif prm.default is prm.empty:
            raise TypeError(f"{getattr(fn, '__module__', '')}.{fn.__name__} needs '{name}', which the studio does not "
                            "have — the modules are from different Frontier versions")
    return fn(**kw)


def _shots(job: Path, script: dict, words: list, ctx: dict, ledger, log, dry: bool) -> list:
    """The shots; with the Flow presenter every tier plans and prices its talking shots as Flow takes (Veo speaks the
    line, $0.19 a take) — the budget fit then never downgrades the b-roll to pay for a HeyGen/Kling talk it will not
    buy."""
    SH = _mod("shorts_shots")
    if (ctx.get("settings") or {}).get("talk_engine") == "flow" and SH is not None and hasattr(SH, "talk_engine"):
        with SH.talk_engine("flow"):
            return _shots_run(job, script, words, ctx, ledger, log, dry)
    return _shots_run(job, script, words, ctx, ledger, log, dry)


def _shots_run(job: Path, script: dict, words: list, ctx: dict, ledger, log, dry: bool) -> list:
    """=== Shorts: keyframes / presenter / action shots ===, through shorts_shots: the shot plan (cached in shots.json,
    planned again when the script, the tier or the voice changed), the keyframes, then the clips — the speaking ones
    first. shorts_shots reuses every keyframe and clip whose inputs did not change."""
    mv = _mv()
    SH = _mod("shorts_shots")
    tier = ctx["tier"]
    plan_fn = _fn(SH, "plan_shots")
    kf_fn = _fn(SH, "render_keyframes", "keyframes", "make_keyframes")
    clip_fn = _fn(SH, "render_clips", "clips", "make_clips")
    if plan_fn is None or kf_fn is None or clip_fn is None:
        if not dry:
            raise RuntimeError("shorts_shots.py is missing or incomplete — Frontier cannot film the shots. "
                               "Reinstall Frontier.")
        mv.step("Shorts: keyframes")
        shots = _local_shots(job, script, words, ctx["persona_img"], ctx["packshot"], log)
        mv.step("Shorts: presenter")
        log("presenter: DRY stand-in clips")
        mv.step("Shorts: action shots")
        log("action shots: DRY stand-in clips")
        return shots
    voice = job / "voice.mp3"
    pool = {"job": job, "script": script, "words": words, "tier": tier, "log": log, "dry": dry, "ledger": ledger,
            "budget_usd": max(0.0, float(ledger.d.get("budget_usd") or 0) - ledger.run_spent),
            "persona": ctx["persona"], "product": ctx["product"], "settings": ctx["settings"],
            "persona_master": ctx["persona_img"], "persona_image": ctx["persona_img"], "packshot": ctx["packshot"],
            "voice_mp3": voice, "voice": voice, "beat_times": beat_times(script, words, sc.duration(voice))}
    mv.step("Shorts: keyframes")
    core = sc.read_json(job / "_core.json", {}) or {}
    pkey = hashlib.sha1(json.dumps([[b.get("line"), b.get("shot"), b.get("role"), b.get("on_screen"), b.get("emphasis")]
                                    for b in script.get("beats") or []] + [tier, (sc.read_json(job / "voice.json", {})
                                                                                  or {}).get("key")]
                                   + ([ctx["settings"].get("talk_engine")] if (ctx.get("settings") or {}).get(
                                       "talk_engine") == "flow" else []),
                                   sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    if core.get("shots_key") != pkey and (job / "shots.json").is_file():
        (job / "shots.json").replace(job / "shots.prev.json")
        log("shots: the script, the tier or the voice changed — planning the shots again (finished clips are reused)")
    shots = sc.load_shots(job)
    if not shots:
        shots = _call_named(plan_fn, pool)
        if not isinstance(shots, list) or not shots:
            raise RuntimeError("The shot plan came back empty.")
        sc.save_shots(job, shots)
        core["shots_key"] = pkey
        sc.write_json(job / "_core.json", core)
        log(f"shots: {len(shots)} planned — " + ", ".join(
            f"{t} {sum(1 for s in shots if s.get('type') == t)}" for t in sc.SHOT_TYPES
            if any(s.get("type") == t for s in shots)))
    else:
        log(f"cached: shots.json ({len(shots)} shots)")
    pool["shots"] = shots
    shots = _call_named(kf_fn, pool) or sc.load_shots(job)
    sc.save_shots(job, shots)
    # the clips: the speaking ones under "presenter", the rest under "action shots". A shorts_shots that draws them
    # all in one call (no `kinds`) does everything in the first call; the second then only finds them done.
    mv.step("Shorts: presenter")
    if (ctx.get("settings") or {}).get("talk_engine") == "flow" and any(s.get("type") in sc.SPEAKING for s in shots):
        FL = _mod("shorts_flow")
        if FL is None:
            raise RuntimeError("shorts_flow.py is missing — the Flow presenter cannot be drawn. Reinstall Frontier.")
        shots = FL.presenter(job, shots, script, ctx, ledger, log, dry)
    elif any(s.get("type") in sc.SPEAKING for s in shots):
        pool.update(shots=shots, kinds=sc.SPEAKING)
        shots = _call_named(clip_fn, pool) or sc.load_shots(job)
        sc.save_shots(job, shots)
    else:
        log("presenter: no speaking shots in this script")
    mv.step("Shorts: action shots")
    rest = tuple(t for t in sc.SHOT_TYPES if t not in sc.SPEAKING)
    if any(s.get("type") in rest and not (s.get("clip") and (job / str(s["clip"])).is_file()) for s in shots):
        pool.update(shots=shots, kinds=rest)
        shots = _call_named(clip_fn, pool) or sc.load_shots(job)
        sc.save_shots(job, shots)
    else:
        log("action shots: " + ("all drawn" if any(s.get("type") in rest for s in shots) else "none in this script"))
    missing = [s.get("n") for s in shots if not s.get("clip") or not (job / str(s.get("clip"))).is_file()]
    if missing:
        raise RuntimeError(f"{len(missing)} shot(s) have no clip ({', '.join(map(str, missing[:8]))}) — run it again "
                           "to retry them; the finished shots are kept.")
    return shots


def _edit_key(job: Path, settings: dict) -> str:
    def sha(p):
        try:
            return hashlib.sha1(Path(p).read_bytes()).hexdigest()[:12]
        except OSError:
            return ""
    keep = {k: settings.get(k) for k in ("caption_style", "music", "ai_label", "exports", "cta", "language",
                                         "voice_room", "look", "talk_engine")}
    # the editor's own version too: a Frontier update that changes the cut (e.g. no captions over a text card) must
    # re-cut a finished short when it is made again — shorts_edit's step caches still reuse whatever did not change.
    # AUDIO_VERSION: a change to the sound only (the room on the voice) re-mixes without re-rendering the pictures
    ed = _mod("shorts_edit")
    ver = str(getattr(ed, "VERSION", "") or "") + "/" + str(getattr(ed, "AUDIO_VERSION", "") or "")
    flow = sha(job / "flow" / "rebuild.json") if settings.get("talk_engine") == "flow" else ""
    fire = ""
    if settings.get("look") == "fire":                   # a FIRE update (its version, its page) re-cuts on "make again"
        sf = _mod("shorts_fire")
        if sf is not None:
            fire = str(getattr(sf, "VERSION", "")) + "/" + "".join(sha(sf.ASSETS / n) for n in ("overlay.html",
                                                                                                  "overlay.js"))
    return hashlib.sha1(json.dumps([sha(job / "voice.json"), sha(job / "shots.json"), sha(job / "script.json"), keep,
                                    ver, flow, fire], sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _edit(job: Path, script: dict, shots: list, settings: dict, ctx: dict, log, dry: bool, voice_mp3=None,
          words=None) -> dict:
    """=== Shorts: edit === and === Shorts: exports ===: the master, then the ad cut, the teaser, the poster and
    post.txt. Skipped when every file is there and nothing that shapes them changed."""
    mv = _mv()
    ED = _mod("shorts_edit")
    want = settings.get("exports") or list(EXPORTS)
    core = sc.read_json(job / "_core.json", {}) or {}
    key = _edit_key(job, settings)
    have = {"master": mv.final_video(job), "ad_cut": job / "ad_cut.mp4", "teaser": job / "teaser.mp4",
            "poster": job / "poster.jpg"}
    need = ["master", "poster"] + [x for x in ("ad_cut", "teaser") if x in want]
    mv.step("Shorts: edit")
    if core.get("edit_key") == key and all(have[x].is_file() for x in need):
        log("cached: the master and its exports are up to date")
        mv.step("Shorts: exports")
        _write_post(job, script, settings)
        return {k: have[k] for k in need}
    asm = _fn(ED, "assemble", "edit", "render_master")
    exp = _fn(ED, "exports", "make_exports")
    kw = dict(log=log, dry=dry, settings=settings, persona=ctx["persona"], product=ctx["product"], shots=shots,
              script=script, voice_mp3=Path(voice_mp3) if voice_mp3 else job / "voice.mp3",
              words=words if words is not None else sc.load_words(job))
    res = None
    if asm is None:
        if not dry:
            raise RuntimeError("shorts_edit.py is missing — Frontier cannot cut the video. Reinstall Frontier.")
        master = _local_edit(job, shots, log)
    else:
        res = _call(asm, job, **kw)                 # keywords only: shorts_edit.assemble(job, shots=, script=, …)
        got = res.get("master") if isinstance(res, dict) else res
        master = Path(got) if got else job / "video.mp4"
        if master != job / "video.mp4" and master.is_file():
            master.replace(job / "video.mp4")
        master = job / "video.mp4"
    if not master.is_file() or sc.duration(master) < 1.0:
        raise RuntimeError("The edit did not produce a video.")
    if isinstance(res, dict):
        for w in list(res.get("warnings") or [])[:6]:
            log(f"⚠ edit: {str(w)[:160]}")
    mv.step("Shorts: exports")
    if exp is not None:
        out = _call(exp, job, **kw) or {}
    elif isinstance(res, dict):
        out = res                                   # assemble made the exports too
        log("exports: " + ", ".join(k.replace("_", " ") for k in ("ad_cut", "teaser", "poster", "post")
                                    if res.get(k) and Path(res[k]).is_file()))
    elif dry:
        out = _local_exports(job, script, settings, log)
    else:
        raise RuntimeError("shorts_edit.py made no exports — reinstall Frontier.")
    files = {"master": master}
    names = {"ad_cut": "ad_cut.mp4", "teaser": "teaser.mp4", "poster": "poster.jpg"}
    for k, name in names.items():
        p = (out or {}).get(k) if isinstance(out, dict) else None
        if not p and isinstance(out, dict) and k in out and (k == "poster" or k in want):
            # the editor ran and could not make this one: the file of an EARLIER edit is not this video's — it
            # must not be published beside the new master, nor make the next run think the exports are done
            (job / name).unlink(missing_ok=True)
        p = Path(p) if p else have[k]
        if p.is_file() and p.resolve() != (job / name).resolve():
            shutil.copyfile(p, job / name)          # every export sits in the video's folder under its own name
            p = job / name
        if p.is_file():
            files[k] = p
    post = (out or {}).get("post") if isinstance(out, dict) else None
    if isinstance(post, (str, Path)) and str(post).strip():
        pp = Path(str(post)) if len(str(post)) < 1000 and "\n" not in str(post) else None
        if pp is not None and pp.is_file():
            if pp.resolve() != (job / "post.txt").resolve():
                shutil.copyfile(pp, job / "post.txt")
        elif not (job / "post.txt").is_file():
            (job / "post.txt").write_text(str(post).strip() + "\n", encoding="utf-8")
    _write_post(job, script, settings)
    missing = [k for k in ("ad_cut", "teaser") if k in want and k not in files]
    if missing:
        log(f"⚠ exports: no {' / '.join(m.replace('_', ' ') for m in missing)} — the master is fine")
    core["edit_key"] = key if not missing else ""
    core["edited"] = _now()
    sc.write_json(job / "_core.json", core)
    return files


def _publish(job: Path, title: str, files: dict, log) -> Path:
    """The master moves up into OUTPUT_ROOT/shorts/<title>/ like every Frontier video; the ad cut, the teaser,
    the poster and the caption are copied beside it, named after it."""
    mv = _mv()
    mv.step("Shorts: publish")
    final = mv.publish_named_copy(job, title)
    home = mv.main_dir(job)
    if Path(final).parent == home and home != job:
        stem = Path(final).stem
        for src, label in ((job / "ad_cut.mp4", "ad cut.mp4"), (job / "teaser.mp4", "teaser.mp4"),
                           (job / "poster.jpg", "poster.jpg"), (job / "post.txt", "post.txt")):
            dest = home / f"{stem} - {label}"
            try:
                if src.is_file():
                    shutil.copy2(src, dest)
                elif dest.is_file():
                    dest.unlink()               # an earlier render's export: it no longer matches the master beside it
            except OSError as e:
                log(f"⚠ could not {'copy' if src.is_file() else 'remove the old'} {label} beside the video ({e})")
    return Path(final)


def run(spec: dict, sink=None) -> Path:
    """One short, start to finish (app.py's queue calls this with the spec enqueue() made). Resumable: every step
    reuses what an earlier run of this video finished."""
    mv = _mv()
    old = mv._SINK
    mv._SINK = sink
    try:
        return _run(spec, mv)
    finally:
        mv._SINK = old


def _run(spec: dict, mv) -> Path:
    log = mv.log
    dry = sc.dry(spec.get("dry"))
    slug = str(spec.get("slug") or "")
    job = sc.work_dir(slug)
    rs = sc.read_json(job / "run_spec.json", {}) or {}
    batch_id = str(spec.get("batch") or rs.get("batch") or "")
    index = spec.get("index") if spec.get("index") is not None else rs.get("index")
    title = str(spec.get("title") or rs.get("title") or slug)
    secs = int(spec.get("seconds") or rs.get("seconds") or 45)
    mv.step(f"Title: {title}  ({secs} s short)")
    _set_concept(batch_id, index, state="rendering", error=None, note=None, started=_now(), queued=_now())
    try:
        mv.step("Shorts: brief")
        if not job.is_dir():
            raise RuntimeError("This video's folder is gone — queue it again from its batch.")
        b = load(batch_id) if batch_id and exists(batch_id) else {}
        script = sc.read_json(job / "script.json")
        if not isinstance(script, dict) and batch_id and index is not None:
            script = sc.read_json(_script_path(batch_id, int(index)))
        script = _check_script(script)
        settings = clean_settings({}, rs.get("settings") or b.get("settings"))
        persona = dict(rs.get("persona") or b.get("persona") or {})
        product = dict(b.get("product") or {})
        tier = str((spec.get("budget") or rs.get("budget") or {}).get("tier") or settings["budget"]["tier"])
        budget = float((spec.get("budget") or rs.get("budget") or {}).get("usd_per_video") or 0) or \
            cap_usd(settings)
        bdir = sc.batch_dir(batch_id) if batch_id else job
        persona_img = bdir / str(persona.get("image") or "persona/master.jpg")
        packshot = bdir / "product" / "packshot.png"
        if not persona_img.is_file():
            raise RuntimeError("The character's picture is gone — pick the character again in the batch.")
        ledger = sc.Ledger(job, budget)
        sc.write_json(ledger.path, ledger.d)          # costs.json from the start: the budget, then every paid call
        # the words as plain text beside the video (the library's "Script" and /f/script read script.txt)
        (job / "script.txt").write_text("\n\n".join(_strip_tags(str(bt.get("line") or "")) for bt in script["beats"]
                                                    if str(bt.get("line") or "").strip()) + "\n", encoding="utf-8")
        words_n = len(_strip_tags(spoken_text(script)).split())
        log(f"brief: {script.get('format_id') or 'short'} · {len(script['beats'])} beats · {words_n} words · "
            f"target {secs} s · {tier} · budget ${budget:.2f}{' · DRY (no paid calls)' if dry else ''}")
        open_flags = ((script.get("linter") or {}).get("remaining") or []) if isinstance(script.get("linter"), dict) else []
        for f in open_flags[:5]:
            log(f"⚠ claims check: beat {f.get('beat')}: {str(f.get('text') or '')[:100]} — {f.get('rule', '')}")
        if ledger.spent:
            log(f"spent so far on this video: ${ledger.spent:.2f}")
        flow = settings.get("talk_engine") == "flow"
        if any(str((bt.get("shot") or {}).get("type") or "") in sc.SPEAKING for bt in script["beats"]):
            stop = preflight(tier, dry, settings.get("talk_engine") or "standard")
            if stop:
                raise RuntimeError(" ".join(stop) + (" Nothing was paid for this video." if not ledger.spent else ""))
        force = bool(spec.get("force"))

        mv.step("Shorts: voice")
        _voice(job, script, persona, ledger, log, dry, force=force)
        words = sc.load_words(job)
        ctx = {"tier": tier, "persona": persona, "product": product, "settings": settings,
               "persona_img": persona_img, "packshot": packshot if packshot.is_file() else None}
        shots = _shots(job, script, words, ctx, ledger, log, dry)
        qa = sc.read_json(job / "qa.json")
        if isinstance(qa, dict) and qa.get("warnings"):
            for w in list(qa["warnings"])[:5]:
                log(f"⚠ QA: {str(w)[:160]}")
        if flow and any(s.get("type") in sc.SPEAKING for s in shots):
            # the Flow takes set their own length: the short is laid on a new clock (flow/), the edit cuts that one
            FL = _mod("shorts_flow")
            if FL is None:
                raise RuntimeError("shorts_flow.py is missing — the Flow presenter cannot be cut. Reinstall Frontier.")
            shots_e, words_e, voice_e = FL.rebuild(job, shots, words, job / "voice.mp3", log)
            files = _edit(job, script, shots_e, settings, ctx, log, dry, voice_mp3=voice_e, words=words_e)
        else:
            files = _edit(job, script, shots, settings, ctx, log, dry)
        final = _publish(job, title, files, log)
        led = sc.Ledger(job)
        log(f"costs: ${led.spent:.2f}" + (f" · {led.d.get('heygen_credits')} HeyGen credits"
                                          if led.d.get("heygen_credits") else "") + f" (budget ${budget:.2f})")
        _set_concept(batch_id, index, state="done", error=None, ended=_now(), slug=slug)
        mv.step(f"DONE -> {final}")
        return final
    except BaseException as e:                                   # noqa: BLE001 - recorded on the card, then re-raised
        _set_concept(batch_id, index, state="error", error=_clean_err(e), ended=_now())
        raise


# ── 8. the estimate ─────────────────────────────────────────────────────────────
def _mix_of(script: dict, seconds: float, tier: str = "standard", fmt: str = "auto") -> dict:
    """Seconds per shot type: from a script's beats (by their words), else the format's typical beat plan
    (shorts_brief.typical_mix), else the default mix."""
    if not (isinstance(script, dict) and script.get("beats")):
        tm = _fn(_mod("shorts_brief"), "typical_mix")
        if tm is not None:
            try:
                mix = {str(k): float(v) for k, v in (tm(fmt or "auto", seconds, tier) or {}).items() if float(v) > 0}
                tot = sum(mix.values())
                if tot > 0:
                    return {k: seconds * v / tot for k, v in mix.items()}
            except Exception:                                    # noqa: BLE001 - the default mix below
                pass
    if isinstance(script, dict) and script.get("beats"):
        n = {}
        for b in script["beats"]:
            t = str((b.get("shot") or {}).get("type") or "talk")
            n[t] = n.get(t, 0) + max(1, len(_strip_tags(str(b.get("line") or "")).split()))
        tot = sum(n.values()) or 1
        return {t: seconds * c / tot for t, c in n.items()}
    return {t: seconds * f for t, f in DEFAULT_MIX.items()}


def _shots_price(SH, tier: str, kind: str, seconds: float):
    """shorts_shots' own price for `seconds` of `kind` on `tier` ($, credits) — None when it has no price function."""
    # shot_price first: shorts_shots.price(eid, seconds, images) is its ENGINE-level price — another signature
    fn = _fn(SH, "shot_price", "price_of")
    if fn is None:
        return None
    try:
        r = fn(tier, kind, seconds)
        if isinstance(r, dict):
            return float(r.get("usd") or 0), float(r.get("credits") or 0)
        if isinstance(r, (tuple, list)):
            return float(r[0] or 0), float(r[1] or 0) if len(r) > 1 else 0.0
        return float(r or 0), 0.0
    except Exception:                                            # noqa: BLE001
        return None


def _heygen_rate() -> float:
    """Credits a second of the HeyGen engine set up (Avatar III unless HEYGEN_AVATAR_ENGINE=iv): measured here, else
    heygen.RATE."""
    try:
        import heygen
        return float(heygen.credits_per_s()[0])
    except Exception:                                            # noqa: BLE001
        pass
    return _HEYGEN_CR_S


def _per_shot_tier(SH, tier: str) -> bool:
    """A tier that routes every shot on its own (smart): its price depends on what each shot does."""
    try:
        return bool(((SH.tiers() if SH is not None else {}).get(tier) or {}).get("per_shot"))
    except Exception:                                            # noqa: BLE001 - an older camera department
        return False


def _one_tier(tier: str, seconds: float, script: dict, SH, fmt: str = "auto") -> dict:
    mix = _mix_of(script, seconds, tier, fmt)
    voice_usd = seconds * CHARS_PER_S / 1000.0 * ELEVEN_USD_PER_1K * 1.2     # a retake now and then
    es = _fn(SH, "estimate_script")
    if es is not None and isinstance(script, dict) and script.get("beats") and _per_shot_tier(SH, tier):
        # smart with a written script: the real plan shot by shot (routing + its budget fit), not a mix of types —
        # this is what the run's cap (× CAP_HEADROOM) and the budget guard are set from
        try:
            r = es(script, tier)
            sp = r.get("split") or {}
            split = {"keyframes": float(sp.get("keyframe") or 0), "talk": float(sp.get("talk") or 0),
                     "i2v": float(sp.get("i2v") or 0), "lipsync": float(sp.get("lipsync") or 0), "voice": voice_usd,
                     "music": 0.0}
            return {"per_video_usd": round(sum(split.values()), 2),
                    "heygen_credits": round(float(r.get("credits") or 0), 1),
                    "split": {k: round(v, 3) for k, v in split.items()}, "line": TIER_LINES.get(tier, ""),
                    "engines": r.get("engines") or {}, "shots": r.get("shots"), "routes": r.get("routes") or []}
        except Exception as e:                                   # noqa: BLE001 - the mix estimate below
            _print(f"⚠ shorts_shots.estimate_script failed ({str(e)[:120]}) — pricing the mix of shot types")
    em = _fn(SH, "estimate_mix")
    if em is not None:
        # the camera department prices its own engines (quoted prices, cached a day) for this mix of shot types
        try:
            r = em(seconds, tier, {k: v for k, v in mix.items() if v > 0})
            sp = r.get("split") or {}
            split = {"keyframes": float(sp.get("keyframe") or sp.get("keyframes") or 0),
                     "talk": float(sp.get("talk") or 0), "i2v": float(sp.get("i2v") or 0),
                     "lipsync": float(sp.get("lipsync") or 0), "voice": voice_usd, "music": 0.0}
            return {"per_video_usd": round(sum(split.values()), 2), "heygen_credits": round(float(r.get("credits") or 0), 1),
                    "split": {k: round(v, 3) for k, v in split.items()}, "line": TIER_LINES.get(tier, ""),
                    "engines": r.get("engines") or {}, "shots": r.get("shots")}
        except Exception as e:                                   # noqa: BLE001 - CORE's own table below
            _print(f"⚠ shorts_shots.estimate_mix failed ({str(e)[:120]}) — using the built-in price table")
    rate = _heygen_rate()
    split = {"keyframes": 0.0, "talk": 0.0, "i2v": 0.0, "lipsync": 0.0, "voice": 0.0, "music": 0.0}
    credits = 0.0
    for kind, secs in mix.items():
        if secs <= 0:
            continue
        own = _shots_price(SH, tier, kind, secs)
        if own is not None:
            usd, cr = own
        else:
            usd = secs * float((_FALLBACK_PRICE.get(kind) or {}).get(tier, 0.0))
            cr = secs * rate if kind in _HEYGEN_TYPES.get(tier, ()) else 0.0
            if cr:
                usd = cr * sc.USD_PER_HEYGEN_CREDIT
        credits += cr
        split["talk" if kind in sc.SPEAKING and (cr or kind == "talk") else "i2v"] += usd
    n_shots = max(3, int(round(seconds / 3.5)))
    own_kf = _fn(SH, "keyframe_price")
    try:
        per_kf = float(own_kf(tier)) if own_kf else float(_FALLBACK_PRICE["keyframe"][tier])
    except Exception:                                            # noqa: BLE001
        per_kf = float(_FALLBACK_PRICE["keyframe"][tier])
    split["keyframes"] = n_shots * per_kf
    split["voice"] = voice_usd
    total = sum(split.values())
    return {"per_video_usd": round(total, 2), "heygen_credits": round(credits, 1),
            "split": {k: round(v, 3) for k, v in split.items()}, "line": TIER_LINES.get(tier, "")}


def estimate(settings: dict = None, script: dict = None) -> dict:
    """What one video and the whole batch cost, for the chosen tier and for every tier (the Budget step's chips).
    Prices come from shorts_shots when it has them, else from the research price table above."""
    st = clean_settings(settings or {}, DEFAULT_SETTINGS if not settings else None)
    tier = st["budget"]["tier"]
    seconds = float(st["seconds"])
    count = int(st["count"])
    SH = _mod("shorts_shots")
    own = _fn(SH, "estimate")
    tiers = {}
    for t in sc.TIERS:
        r = None
        if own is not None:
            try:
                r = own(dict(st, budget=dict(st["budget"], tier=t)), script)
            except Exception:                                    # noqa: BLE001 - our own table below
                r = None
        if not (isinstance(r, dict) and isinstance(r.get("per_video_usd"), (int, float))):
            fmts = [f for f in st.get("formats") or [] if f != "auto"]
            r = _one_tier(t, seconds, script, SH, fmts[0] if len(fmts) == 1 else "auto")
        r["total_usd"] = round(float(r["per_video_usd"]) * count, 2)
        r["total_credits"] = round(float(r.get("heygen_credits") or 0) * count, 1)
        r.setdefault("line", TIER_LINES.get(t, ""))
        tiers[t] = r
    # reach videos run 30-45 s whatever the batch length (shorts_brief.track_seconds): the batch total counts them
    # at their own length; "per video" stays the batch length's price
    brief = _mod("shorts_brief") if script is None else None
    tracks_fn, secs_fn = _fn(brief, "batch_tracks"), _fn(brief, "track_seconds")
    if tracks_fn is not None and secs_fn is not None:
        try:
            n_reach = sum(1 for x in tracks_fn(st) if x == "reach")
            r_secs = int(secs_fn("reach", seconds))
        except Exception:                                        # noqa: BLE001 - the plain total stands
            n_reach, r_secs = 0, int(seconds)
        if n_reach and r_secs != int(seconds):
            st_r = dict(st, seconds=r_secs)
            for t in sc.TIERS:
                rr = None
                if own is not None:
                    try:
                        rr = own(dict(st_r, budget=dict(st_r["budget"], tier=t)), None)
                    except Exception:                            # noqa: BLE001
                        rr = None
                if not (isinstance(rr, dict) and isinstance(rr.get("per_video_usd"), (int, float))):
                    fmts = [f for f in st.get("formats") or [] if f != "auto"]
                    rr = _one_tier(t, float(r_secs), None, SH, fmts[0] if len(fmts) == 1 else "auto")
                r = tiers[t]
                r["total_usd"] = round(float(r["per_video_usd"]) * (count - n_reach)
                                       + float(rr["per_video_usd"]) * n_reach, 2)
                r["total_credits"] = round(float(r.get("heygen_credits") or 0) * (count - n_reach)
                                           + float(rr.get("heygen_credits") or 0) * n_reach, 1)
    if st.get("talk_engine") == "flow":
        FL = _mod("shorts_flow")
        if FL is not None:
            speak_s = seconds * 0.6                          # the presenter speaks about 60 % of a short
            fl = FL.estimate(max(1, int(round(speak_s / 5.5))), speak_s)["usd"]
            for t, r in tiers.items():
                sp = r.get("split") if isinstance(r.get("split"), dict) else {}
                was = float(sp.get("talk") or 0) + float(sp.get("lipsync") or 0) if sp else \
                    float(r.get("heygen_credits") or 0) * sc.USD_PER_HEYGEN_CREDIT
                r["per_video_usd"] = round(max(0.1, float(r["per_video_usd"]) - was) + fl, 2)
                r["total_usd"] = round(r["per_video_usd"] * count, 2)
                r["heygen_credits"], r["total_credits"] = 0.0, 0.0
                if sp:
                    r["split"] = dict(sp, talk=round(fl, 2), lipsync=0.0)
    cur = tiers[tier]
    cap = float(st["budget"].get("usd_per_video") or 0)
    try:
        import heygen
        hg = bool(heygen.connected())
    except Exception:                                            # noqa: BLE001
        hg = False
    eleven = bool((os.environ.get("ELEVENLABS_API_KEY") or "").strip())
    notes = []
    if not hg:
        notes.append("HeyGen is not connected — Connect HeyGen in Models & Keys; the presenter falls back to Pruna.")
    if not eleven:
        notes.append("No ELEVENLABS_API_KEY — the voice comes from your other voice service, not Eleven v4.")
    if cap and cap < cur["per_video_usd"] * 0.8:
        notes.append(f"Your cap of ${cap:.2f} is under this tier's ≈ ${cur['per_video_usd']:.2f}: shots are downgraded "
                     "to stay inside it.")
    return {"tier": tier, "count": count, "seconds": int(seconds), "per_video_usd": cur["per_video_usd"],
            "total_usd": cur["total_usd"], "heygen_credits": cur["heygen_credits"],
            "total_credits": cur["total_credits"], "split": cur["split"], "tiers": tiers,
            "cap_usd": cap or round(max(0.5, cur["per_video_usd"] * CAP_HEADROOM), 2), "cap_set": bool(cap),
            "heygen": {"connected": hg, "credits_per_s": _heygen_rate(), "usd_per_credit": sc.USD_PER_HEYGEN_CREDIT},
            "voice": {"provider": "elevenlabs" if eleven else "fallback",
                      "note": "" if eleven else "Eleven v4 needs ELEVENLABS_API_KEY in Models & Keys."},
            "notes": notes}


# ── 9. what the page shows ──────────────────────────────────────────────────────
def _url(batch_id: str, rel: str, p: Path = None) -> str:
    v = ""
    try:
        if p is not None:
            v = f"?v={int(p.stat().st_mtime)}"
    except OSError:
        v = ""
    return f"/api/shorts/{batch_id}/media/{rel}{v}"


def video_files(batch_id: str, c: dict) -> dict:
    """URLs of a card's finished files (master, ad cut, teaser, poster, post) — only those on disk."""
    out = {}
    if not c.get("slug"):
        return out
    mv = _mv()
    try:
        job = sc.work_dir(c["slug"])
    except ValueError:
        return out
    if not job.is_dir():
        return out
    n = int(c.get("index") or 0)
    master = mv.final_video(job)
    if master.is_file():
        out["master"] = _url(batch_id, f"videos/{n}/video.mp4", master)
    for k, name in (("ad_cut", "ad_cut.mp4"), ("teaser", "teaser.mp4"), ("poster", "poster.jpg"), ("post", "post.txt")):
        if (job / name).is_file():
            out[k] = _url(batch_id, f"videos/{n}/{name}", job / name)
    return out


def view(batch_id: str, live=None) -> dict:
    """batch.json as the page needs it: scripts inline, picture URLs, each card's files, costs and live state.
    live(slug) -> {state, line, progress} from the app's queue, or None when the app does not know the slug."""
    with _lock(batch_id):
        b = load(batch_id)
        if _stale_tasks(b):
            _write_batch(batch_id, b)
    d = sc.batch_dir(batch_id)
    out = json.loads(json.dumps(b))
    pd = d / "product"
    out["images"] = [{"name": p.name, "url": _url(batch_id, f"product/{p.name}", p)} for p in _images(pd)]
    out["packshot_url"] = _url(batch_id, "product/packshot.png", pd / "packshot.png") \
        if (pd / "packshot.png").is_file() else ""
    per = out.get("persona") or {}
    if per.get("image") and (d / per["image"]).is_file():
        per["image_url"] = _url(batch_id, per["image"], d / per["image"])
    out["mode"] = batch_mode(b)
    ch = out.get("character") or {}
    if ch.get("source") == "upload" and (d / "persona" / "upload.jpg").is_file():
        ch["image_url"] = _url(batch_id, "persona/upload.jpg", d / "persona" / "upload.jpg")
    elif ch.get("avatar_id"):
        ch["image_url"] = f"/api/studio/avatar/{ch['avatar_id']}.jpg?w=480"
    out["niches"] = niches()
    out["formats"] = _formats()
    eleven = bool((os.environ.get("ELEVENLABS_API_KEY") or "").strip())
    out["voice_service"] = {"provider": "elevenlabs" if eleven else "fallback",
                            "note": "" if eleven else "No ELEVENLABS_API_KEY — the voice comes from your other voice "
                                                      "service, not Eleven v4. Add the key in Models & Keys."}
    mv = _mv()
    stale = {}
    for c in out.get("concepts") or []:
        if isinstance(c.get("script"), str) and c["script"]:
            s = sc.read_json(d / c["script"])
            c["script_path"] = c["script"]
            c["script"] = s if isinstance(s, dict) else None
        lv = live(c["slug"]) if (live and c.get("slug")) else None
        if lv:
            c["job"] = lv
            if lv.get("state") == "running":
                c["state"] = "rendering"
            elif lv.get("state") == "queued":
                c["state"] = "queued"
        elif live is not None and c.get("state") in ("queued", "rendering") and _age(c.get("queued")) > 30:
            # the app no longer knows it: Frontier restarted (the queue lives in memory) or the queue was cleared
            done = False
            try:
                done = bool(c.get("slug")) and mv.final_video(sc.work_dir(c["slug"])).is_file()
            except ValueError:
                pass
            c["state"] = "done" if done else "draft"
            if not done:
                c["note"] = "Stopped before it finished — make it again; the finished steps are reused."
            stale[int(c.get("index") or 0)] = (c["state"], c.get("note"))
        c["files"] = video_files(batch_id, c)
        if c.get("slug"):
            try:
                cj = sc.read_json(sc.work_dir(c["slug"]) / "costs.json", {}) or {}
                if cj:
                    c["costs"] = {"usd_total": cj.get("usd_total", 0), "heygen_credits": cj.get("heygen_credits", 0),
                                  "budget_usd": cj.get("budget_usd", 0)}
                post = sc.work_dir(c["slug"]) / "post.txt"
                if post.is_file():
                    c["caption"] = post.read_text(encoding="utf-8")[:4000]
            except ValueError:
                pass
    out["usd_total"] = round(sum(float((c.get("costs") or {}).get("usd_total") or 0) for c in out.get("concepts") or [])
                             + sum(float(x.get("usd") or 0) for x in out.get("costs") or []), 2)
    if stale:
        def fix(b2):
            for c2 in b2.get("concepts") or []:
                k = int(c2.get("index") or 0)
                if k in stale and c2.get("state") in ("queued", "rendering"):
                    c2["state"], note = stale[k]
                    if note:
                        c2["note"] = note
        try:
            update(batch_id, fix)
        except (KeyError, ValueError, OSError):
            pass
    return out


def _age(iso) -> float:
    """Seconds since an ISO time this module wrote (a large number when there is none)."""
    try:
        return time.time() - time.mktime(time.strptime(str(iso)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError, OverflowError):
        return 1e9


def media_path(batch_id: str, rel: str) -> Path:
    """A file of the batch (product/…, persona/…, scripts/…) or of one of its videos (videos/<n>/<file>), joined
    safely: no "..", nothing outside the batch's or the video's folder. FileNotFoundError otherwise."""
    rel = str(rel or "").replace("\\", "/").strip()
    parts = rel.split("/")
    if not rel or rel.startswith("/") or ":" in rel or any(p in ("", ".", "..") for p in parts) or \
            any(p.startswith(".") for p in parts):
        raise FileNotFoundError(rel)
    d = sc.batch_dir(batch_id)
    if parts[0] == "videos":
        if len(parts) != 3 or not parts[1].isdigit():
            raise FileNotFoundError(rel)
        allowed = {"video.mp4", "ad_cut.mp4", "teaser.mp4", "poster.jpg", "post.txt", "voice.mp3", "subs.srt",
                   "costs.json", "qa.json", "script.json"}
        name = parts[2]
        if name not in allowed:
            raise FileNotFoundError(rel)
        c = _concept(load(batch_id), int(parts[1]))
        if not c.get("slug"):
            raise FileNotFoundError(rel)
        job = sc.work_dir(c["slug"])
        p = _mv().final_video(job) if name == "video.mp4" else job / name
        if not p.is_file():
            raise FileNotFoundError(rel)
        return p
    if parts[0] not in ("product", "persona", "scripts"):
        raise FileNotFoundError(rel)
    root = d.resolve()
    p = (d / rel).resolve()
    try:
        p.relative_to(root)
    except ValueError:
        raise FileNotFoundError(rel)
    if not p.is_file():
        raise FileNotFoundError(rel)
    return p


# ── command line: python3 shorts.py run <slug> | estimate ──────────────────────
if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    if len(args) >= 2 and args[0] == "run":
        rs0 = sc.read_json(sc.work_dir(args[1]) / "run_spec.json", {}) or {}
        print(run(dict(rs0, slug=args[1])))
    elif args and args[0] == "estimate":
        print(json.dumps(estimate({}), indent=1))
    else:
        print("usage: python3 shorts.py run <slug> | estimate")
