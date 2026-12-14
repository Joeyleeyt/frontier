"""mentor.py — what the MENTOR kit needs beyond its page (assets/kits/mentor.js).

MENTOR is a presenter channel whose graphics live IN his shot, the way Robin's reference (an AI-mastery course intro)
does it: glass cards slide past him at table height, a neon countdown hangs in front of him, a glass badge beside his
head drains to a percentage, his example prompt types itself into a chat bar. Those are OVERLAYS: kits.generate
renders them with a transparent background (kits.render, sc["alpha"] -> a PNG-in-QuickTime .mov) and lists them here
instead of giving them a slot, and after_splice() lays them over the finished film — after the presenter is spliced
in, so they sit over him, not under him.

    media(engine, job, k, sc)     a scene's pictures: a real object is drawn as a product photograph and cut out;
                                  a toon is drawn and rendered by toon.py (folio's people rig, his 2D likeness)
    register(job, k, at, sc, f)   one overlay for after_splice, with its sound marks for the mix (overlay_cues.json)
    overlay_pass(job, video)      composite every listed overlay over `video`, in place (audio copied, length kept)
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
OVERLAYS = ("cards", "timer", "meter", "prompt", "path")
_RESET: set = set()


def is_overlay(sc: dict) -> bool:
    return sc.get("type") in OVERLAYS or (sc.get("type") == "object" and bool(sc.get("over")))


OBJECT_STYLE = (" A studio product photograph: the whole object in frame with a generous margin around it, on a plain "
                "light grey seamless background, soft even light, true-to-life materials and colour, realistic. "
                "No text, no logo, no hands, no people, no other objects.")


def media(engine, job: Path, k: int, sc: dict, log=print) -> bool:
    """Fill in what the scene needs, in place. False when it cannot be made truthfully (the scene is left out)."""
    job = Path(job)
    folder = job / "motion" / "mentor"
    folder.mkdir(parents=True, exist_ok=True)
    t = sc.get("type")
    if t == "cards" and not (sc.get("words_on_cards") or sc.get("items")):
        log("  mentor: a card row with no words is left out")
        return False
    if t == "object" and not sc.get("photo"):
        thing = str(sc.get("thing") or sc.get("draw") or "").strip()
        if not thing:
            return False
        src = folder / f"kit_{k:02d}_object.png"
        try:
            if not (src.exists() and src.stat().st_size > 4096):
                engine.image_gen("A " + thing.rstrip(". ") + "." + OBJECT_STYLE, src, f"object ({thing[:36]})",
                                 kie_create_fn=getattr(engine, "_kie_create", None))
            import photofx
            cut = photofx.cutout(src, folder / "cut", log=log)
            sc["photo"] = str(cut)
        except Exception as e:                            # noqa: BLE001 - a missing object is not the video
            log(f"  mentor: no object for '{thing[:40]}' ({str(e)[:90]})")
            return False
    if t == "toon":
        try:
            import toon
            clip = toon.shot(engine, job, k, sc, log=log)
        except Exception as e:                            # noqa: BLE001 - the presenter's own picture plays instead
            log(f"  mentor: toon {k} not drawn ({type(e).__name__}: {str(e)[:120]})")
            return False
        if not clip:
            return False
        sc["clip"] = str(clip)
    return True


def register(job: Path, k: int, at: float, sc: dict, mov: Path, marks: list) -> None:
    """List one overlay for after_splice, and its sounds for the mix (they have no slot in the plan to hang on)."""
    job = Path(job)
    mo = job / "motion"
    f, cf = mo / "mentor_overlays.json", mo / "overlay_cues.json"
    if str(job) not in _RESET:                            # a new run of this job lists its overlays afresh
        _RESET.add(str(job))
        for p in (f, cf):
            p.unlink(missing_ok=True)
    rows = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    rows = [r for r in rows if r.get("k") != k] + [{"k": k, "at": round(float(at), 3), "dur": float(sc.get("duration") or 4),
                                                   "type": sc.get("type"), "file": str(mov)}]
    f.write_text(json.dumps(sorted(rows, key=lambda r: r["at"]), indent=1), encoding="utf-8")
    cues = json.loads(cf.read_text(encoding="utf-8")) if cf.exists() else []
    cues = [c for c in cues if c[3] != k] + [[round(float(at) + float(a), 3), str(s), float(g), k] for a, s, g in marks]
    cf.write_text(json.dumps(sorted(cues), indent=1), encoding="utf-8")


def cues(job: Path) -> list:
    """[(second, sound, dB)] of the overlays, for sfx.mix."""
    try:
        return [(float(a), str(s), float(g)) for a, s, g, _ in
                json.loads((Path(job) / "motion" / "overlay_cues.json").read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError):
        return []


def _probe(video: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                          "default=nw=1:nk=1", str(video)], capture_output=True, text=True, timeout=120).stdout
    try:
        return float(out.strip())
    except ValueError:
        return 0.0


def overlay_pass(job: Path, video: Path, style: str = "", log=print) -> bool:
    """Every listed overlay over `video`, in place: one encode, audio copied, the length checked."""
    job, video = Path(job), Path(video)
    try:
        rows = [r for r in json.loads((job / "motion" / "mentor_overlays.json").read_text(encoding="utf-8"))
                if Path(r["file"]).exists()]
    except (OSError, ValueError, KeyError):
        return False
    if not rows:
        return False
    dur = _probe(video)
    if dur <= 0:
        return False
    rows = [r for r in rows if r["at"] < dur - 0.3]
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(video)]
    chain, last = [], "[0:v]"
    for i, r in enumerate(rows, 1):
        cmd += ["-i", r["file"]]
        a = float(r["at"])
        chain.append(f"[{i}:v]format=rgba,setpts=PTS-STARTPTS+{a:.3f}/TB[o{i}]")
        chain.append(f"{last}[o{i}]overlay=0:0:eof_action=pass:enable='between(t,{a:.3f},{a + float(r['dur']):.3f})'[v{i}]")
        last = f"[v{i}]"
    tmp = video.with_name(video.stem + "_ov" + video.suffix)
    cmd += ["-filter_complex", ";".join(chain) + f";{last}format=yuv420p[v]", "-map", "[v]", "-map", "0:a?",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-c:a", "copy", "-t", f"{dur:.3f}", "-movflags", "+faststart", str(tmp)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=7200)
        got = _probe(tmp)
        if abs(got - dur) > 0.25:                         # ffmpeg exits 0 on a truncated file
            raise RuntimeError(f"came out {got:.2f}s, expected {dur:.2f}s")
        os.replace(tmp, video)
    except Exception as e:                                # noqa: BLE001 - the film without its overlays is the film
        tmp.unlink(missing_ok=True)
        err = getattr(e, "stderr", b"") or b""
        log(f"  mentor: overlays not laid — {str(e)[:120]} {err[-200:].decode('utf-8', 'replace') if err else ''}")
        return False
    log(f"  mentor: {len(rows)} overlay(s) over the film — " + ", ".join(f"{r['type']} {r['at']:.0f}s" for r in rows))
    return True
