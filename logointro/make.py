"""logointro/make.py — one call from a logo (or a name) to finished intros.

    make(logo, out_dir, brand, variants=[...], name="", plates={variant: {"a": path, "b": path}}, params={})
        -> [{"variant", "mp4", "dur", "secs", "kit_files"}]

Steps: prep (fields, title) once → for every variant: render the picture (WebGL, GPU first) → mix its cue sheet →
mux → out_dir/<slug>_<variant>.mp4. Intermediates go to out_dir/.work/.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import prep, render, sound


def slug(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "logo").encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s[:40] or "logo"


def _scrim_for(plate: Path) -> float:
    """0..0.6: how much to darken behind a light mark, from the plate's brightness where the mark sits."""
    from PIL import Image
    import numpy as np
    im = np.asarray(Image.open(plate).convert("L").resize((192, 108))).astype(np.float32) / 255.0
    centre = im[30:78, 48:144]
    m = float(np.mean(centre ** 2.2) ** (1 / 2.2))
    return round(max(0.0, min(0.78, (m - 0.20) * 2.3)), 3)


def make(logo, out_dir, brand: dict, variants: list, name: str = "", plates=None, params: dict = None,
         log=print, seed: int = 7, niche: str = "", tagline: str = "", vibe: dict = None) -> list:
    """plates: {variant: {"a": path, "b": path}}, or "auto" (director.plates draws them once per brand + niche, cached),
    or None (every variant draws its own procedural world). niche: what the channel covers (plates, globe pins).
    vibe: vibe.direct()'s answer — its pictures' prompts, globe places and the channel's line are used when given."""
    vibe = vibe or {}
    if not tagline and vibe.get("line") and "chapter" in variants:
        tagline = vibe["line"]
    out_dir = Path(out_dir)
    work = out_dir / ".work"
    work.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    rgba = prep.load(logo, brand, name=name) if logo else prep.load(None, brand, name=name)
    meta = prep.build(rgba, work, seed=seed, title=name, brand=brand, tagline=tagline)
    log(f"logointro: prepared {meta['logo_w']}x{meta['logo_h']} · {meta['islands']} shape(s) · {meta['outlines']} outline(s) "
        f"in {time.time() - t0:.1f}s")
    res = []
    from . import director
    for v in variants:
        vp = dict((params or {}).get("*") or {})
        vp.update((params or {}).get(v) or {})
        if v == "globe" and "pins" not in vp and vibe.get("pins"):
            vp["pins"] = [p[:2] for p in vibe["pins"]]
            log(f"logointro: globe pins from the art direction: {', '.join(p[2] for p in vibe['pins'] if len(p) > 2 and p[2])[:120]}")
        if v == "globe" and "pins" not in vp and niche:
            got = director.pins(niche, name)
            if got:
                vp["pins"] = [p[:2] for p in got]
                log(f"logointro: globe pins from the niche: {', '.join(p[2] for p in got if p[2])[:120]}")
        vplates = director.plates(v, name, brand, niche, log=log, vibe=vibe) if plates == "auto" else ((plates or {}).get(v) or {})
        pl = {}
        for k, src in vplates.items():
            if src and Path(src).exists():
                dst = work / f"plate_{v}_{k}{Path(src).suffix.lower()}"
                shutil.copy2(src, dst)
                pl[k] = dst.name
        # contrast gate: a light mark over a bright plate gets a soft dark scrim behind it
        if "scrim" not in vp and meta.get("light"):
            for k in ("b", "a"):
                if k in pl:
                    vp["scrim"] = max(vp.get("scrim", 0.0), _scrim_for(work / pl[k]))
        pic = work / f"{v}.picture.mp4"
        r = render.video(work, v, brand, pic, params=vp, plates=pl, log=log)
        (work / f"{v}.cues.json").write_text(json.dumps({"dur": r["dur"], "cues": r["cues"]}, indent=1), encoding="utf-8")
        wav = work / f"{v}.wav"
        snd = sound.mix(r["cues"], r["dur"], wav, seed=seed, log=log)
        out = out_dir / f"{slug(name or Path(str(logo)).stem)}_{v}.mp4"
        sound.mux(pic, wav, out)
        poster = out.with_suffix(".jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{r['dur'] * 0.72:.2f}", "-i", str(out), "-frames:v", "1",
                        "-vf", "scale=640:-2", "-q:v", "4", str(poster)], capture_output=True, timeout=60)
        res.append({"variant": v, "mp4": str(out), "poster": str(poster) if poster.exists() else "", "dur": r["dur"],
                    "secs": r["secs"], "mode": r["mode"], "kit_files": snd["kit_files"], "cues": len(snd["cues"])})
        log(f"logointro: {v} → {out.name} ({r['dur']:.1f}s, rendered in {r['secs']:.0f}s on {r['mode']}, "
            f"{snd['kit_files']}/{len(snd['cues'])} sounds from the kit)")
        _write(out_dir / "intros.json", res)                      # after every variant: the page shows them as they come
    return res


def _write(path: Path, obj) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def remix(out_dir, seed: int = 7, log=print) -> list:
    """Mix and mux every intro of out_dir again from its saved picture + cue sheet (sound changes, no re-render)."""
    out_dir = Path(out_dir)
    work = out_dir / ".work"
    res = json.loads((out_dir / "intros.json").read_text(encoding="utf-8"))
    for it in res:
        v = it["variant"]
        c = json.loads((work / f"{v}.cues.json").read_text(encoding="utf-8"))
        snd = sound.mix(c["cues"], c["dur"], work / f"{v}.wav", seed=seed, log=log)
        sound.mux(work / f"{v}.picture.mp4", work / f"{v}.wav", Path(it["mp4"]))
        it["kit_files"] = snd["kit_files"]
        log(f"logointro: remixed {Path(it['mp4']).name}")
    return res
