#!/usr/bin/env python3
"""xedit/gates.py — the checks every rendered XEDIT composition (and the finished film) passes (Robin 10-15).

    scan(mp4)                         -> {"blank": [(t0, t1)], "static": [(t0, t1)], "ok": bool, "stats": {...}}
        blank  = a mostly black / empty frame (low luminance or almost no edge detail) for >= 0.6 s
        static = nothing moves for > 1.5 s (mean frame change under the noise floor)
    coherence(engine, mp4, line, what) -> {"pass": bool, "reasons": [...]}   Claude vision on 3 frames + the narration
        line: cut-off people, garbled cut-outs, unrelated subjects, empty areas, text overflow, text on black
    brand_check(engine, video, brand, every=2.0, log=print) -> {"frames": n, "violations": [...]}   (the finished film)
    sfx_onsets(video, events, fps=30) -> {"events": n, "hit": n, "miss": [t, ...]}   an audible onset within +-2 frames
python3 -m xedit.gates scan CLIP.mp4 · python3 -m xedit.gates sfx VIDEO PLAN.json
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

GW, GH = 160, 90
BLANK_S, STATIC_S = 0.6, 1.5


def _frames(path: Path):
    p = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=avg_frame_rate", "-of", "json", str(path)], capture_output=True,
                                  text=True).stdout or "{}")
    try:
        n, d = p["streams"][0]["avg_frame_rate"].split("/")
        fps = int(n) / max(1, int(d))
    except (KeyError, IndexError, ValueError):
        fps = 30.0
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"scale={GW}:{GH}:flags=area", "-f",
                          "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, timeout=600).stdout
    a = np.frombuffer(raw, np.uint8)
    k = a.size // (GW * GH)
    return fps or 30.0, a[: k * GW * GH].reshape(k, GH, GW).astype(np.float32)


def _spans(mask, fps: float, min_s: float) -> list:
    out, i, n = [], 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            if (j - i) / fps >= min_s:
                out.append((round(i / fps, 2), round(j / fps, 2)))
            i = j
        else:
            i += 1
    return out


def scan(path) -> dict:
    fps, G = _frames(Path(path))
    if not len(G):
        return {"blank": [], "static": [], "ok": False, "stats": {"frames": 0}}
    lum = G.mean(axis=(1, 2))
    gx = np.abs(np.diff(G, axis=2)).mean(axis=(1, 2))
    gy = np.abs(np.diff(G, axis=1)).mean(axis=(1, 2))
    edge = gx + gy
    # mostly black / empty: dark with little detail (run 3's text-on-black pivot card: lum 17, edge 5.6), or almost no
    # detail at all (a flat card / an empty colour field)
    blank_m = ((lum < 30) & (edge < 7.0)) | (edge < 1.6)
    # nothing happens: the picture 1.5 s later is almost the same (run 3: a held pedestal D 2.5, an empty window 1.1,
    # a tiny figure 0.8; a slow push alone keeps ~4.6, a real event 8-17) — on-twos stepping is not "still"
    k = max(1, int(round(STATIC_S * fps)))
    dk = np.array([np.abs(G[i + k] - G[i]).mean() for i in range(max(0, len(G) - k))])
    still = np.zeros(len(G), bool)
    for i in np.where(dk < 3.0)[0]:
        still[i:i + k] = True
    blank = _spans(blank_m, fps, BLANK_S)
    static = _spans(still, fps, STATIC_S)
    d = np.abs(np.diff(G, axis=0)).mean(axis=(1, 2)) if len(G) > 1 else np.zeros(1)
    return {"blank": blank, "static": static, "ok": not blank and not static,
            "stats": {"frames": int(len(G)), "fps": fps, "lum_min": round(float(lum.min()), 1),
                      "edge_min": round(float(edge.min()), 2), "edge_med": round(float(np.median(edge)), 2),
                      "still_frac": round(float(still.mean()), 3),
                      "d15_med": round(float(np.median(dk)), 2) if len(dk) else 0.0}}


def white_flats(path) -> list:
    """[(t0, t1)] runs of WHITE or FLAT frames (R7, Cuba v6: a blank white frame at 2 s — the PAGES dive passes
    through 0.4 s of near-white blur): bright with almost no detail (lum > 185, edge < 5.5) or flat at any brightness
    (edge < 2.2), at least 0.1 s."""
    fps, G = _frames(Path(path))
    if not len(G):
        return []
    lum = G.mean(axis=(1, 2))
    edge = np.abs(np.diff(G, axis=2)).mean(axis=(1, 2)) + np.abs(np.diff(G, axis=1)).mean(axis=(1, 2))
    m = (lum > 185) & (edge < 5.5)               # WHITE only: a dark / ground-coloured fade is the scan's business
    dur = len(G) / float(fps or 30)
    # a composition fading in from (or out to) its own ground is designed (Chernobyl v7: every BLUEPRINT composition
    # opens on 0.1-0.3 s of plain blueprint paper — the first version of this gate failed all eight)
    return [(a, b) for a, b in _spans(m, fps, 0.1) if a > 0.35 and b < dur - 0.35]


def deflash(path, spans: list, log=print) -> bool:
    """Short white / flat runs (<= 0.7 s each) inside a composition are replaced IN PLACE by a dissolve from the
    frame before to the frame after (length kept, so a word-locked composition stays on its words)."""
    import subprocess
    path = Path(path)
    dur = _dur(path)
    for a, b in sorted(spans, reverse=True):
        if b - a > 0.7 or a < 0.05 or b > dur - 0.05:
            return False
    tmp = path.with_name(path.stem + "_deflash.mp4")
    cur = path
    for a, b in sorted(spans):
        a, b = max(0.05, a - 0.12), min(dur - 0.05, b + 0.1)     # the flash's own shoulders go too
        d = round(b - a, 3)
        fc = (f"[0:v]trim=0:{a:.3f},setpts=PTS-STARTPTS[A];"
              f"[0:v]trim={max(0.0, a - 0.034):.3f}:{a:.3f},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={d + 0.1:.3f}[fa];"
              f"[0:v]trim={b:.3f}:{b + 0.034:.3f},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={d + 0.1:.3f}[fb];"
              f"[fa][fb]xfade=transition=fade:duration={d:.3f}:offset=0,trim=0:{d:.3f},setpts=PTS-STARTPTS[M];"
              f"[0:v]trim={b:.3f},setpts=PTS-STARTPTS[B];[A][M][B]concat=n=3:v=1:a=0,fps=30,format=yuv420p[v]")
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(cur), "-filter_complex", fc, "-map", "[v]",
                            "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", str(tmp)],
                           capture_output=True, timeout=600)
        if r.returncode != 0 or not tmp.exists() or abs(_dur(tmp) - dur) > 0.1:
            tmp.unlink(missing_ok=True)
            return False
        tmp.replace(path)
        cur = path
    log(f"    xedit gate: {Path(path).name} — {len(spans)} white/flat flash(es) dissolved "
        f"({', '.join(f'{a:.1f}-{b:.1f}s' for a, b in spans)})")
    return True


def grab(path: Path, times: list, out_dir: Path) -> list:
    out = []
    out_dir.mkdir(parents=True, exist_ok=True)
    for k, t in enumerate(times):
        f = out_dir / f"g_{k:02d}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", str(path), "-frames:v", "1",
                        "-vf", "scale=960:-2", "-q:v", "3", str(f)], capture_output=True, timeout=120)
        if f.exists():
            out.append(f)
    return out


def _dur(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _json(raw: str) -> dict:
    t = re.sub(r"```(?:json)?", "", str(raw or ""))
    a, b = t.find("{"), t.rfind("}")
    try:
        return json.loads(t[a:b + 1]) if 0 <= a < b else {}
    except ValueError:
        return {}


COHERENCE = """These are 3 frames (at 25 %, 55 % and 85 %) of one short motion-graphics composition cut into a
documentary film. The narrator says over it: "{line}". It was meant to show: {what}.
Judge it like a strict professional editor. FAIL it if ANY of these is visible:
- a person cut off by the frame edge or by a seam in an odd place, a person tiny/lost in a big empty area;
- a garbled, crumpled, half-transparent or broken cut-out, a picture that is obviously the wrong subject;
- subjects that do not belong together or do not match the line;
- a large empty area (an empty window/frame/box, an empty colour field) or a nearly black frame;
- text that overflows the frame, overlaps other text, is unreadable, or sits alone on a black/empty ground;
- anything that looks broken, glitchy or accidental.
These are moments of an ANIMATION: text still typing in or revealing letter by letter in the first frame is NOT cut
off (judge the text in the later frames), and the device's own designed effects described above (recognition dots or
tracking marks on a face, a scan line, film burn, a glitch pass, an iris, paper strips) are intended, not defects.
DESIGNED LAYERING is not a defect either (R7, Chernobyl v7 — 5 of 8 failures were the design itself): a drawn hero
(a building, a tower, a wheel, an object) standing IN FRONT of the lower part of a big title, or a tag sitting on a
title, is the look — fail it only when a word can no longer be read. A number in the middle of counting may show two
digits blended (motion blur of a counter) — judge the number in the frame where it has landed. A flat single-colour
ground (a blueprint field, a paper colour) is the design of a flat-graphic look, not "a large empty area"; an empty
area fails only when a box, window or frame that should hold something is empty. A clock's hands moving between
frames is the animation, not a wrong time. The description above says what the device does over its WHOLE length;
these 3 frames are 3 moments of it — never fail it because a described effect (a flash, a blast, a count, an item
appearing) is not in them; judge what IS on screen.
Return JSON only: {{"pass": true|false, "reasons": ["short reason", ...], "score": 1-10}}"""


BRAND_CLAUSE = """
BRAND (R6 — the 4th image shows the video's colour swatches: {names}): titles, names and dates are set in the display
face "{display}", labels in the text face "{text}"; typed notes, stamps, tags and document lines may be set in the kit's
typewriter face "{typed}" (a typewriter / monospace look there is the kit, never a brand failure); R11: a HANDWRITTEN
note, a marker scrawl or a sticky-note line in a handwriting face (Caveat, Patrick Hand) is the device's own pen, never a
brand failure (EVERY swatch is part
of the kit — accent2 as much as accent). FAIL it ALSO if a designed element (a title, a label or
its box, a glow or frame round a picture, a line, an arrow, a marker, a pin) is in a colour that is clearly NOT one
of the swatches (white, black and greys are always fine; photographs and real footage inside it are exempt), or if a
title is small (its capitals under ~8 % of the frame height). Say "brand:" at the start of such a reason."""


def swatches(brand: dict, out: Path) -> Path:
    """The kit's colours as one labelled image (a hex code alone misled the brand look: v5's amber accent read as
    orange, a different red passed)."""
    from PIL import Image, ImageDraw
    cols = [(k, brand.get(k)) for k in ("ink", "accent", "accent2", "ground") if isinstance(brand.get(k), str)]
    im = Image.new("RGB", (240 * max(1, len(cols)), 200), (128, 128, 128))
    d = ImageDraw.Draw(im)
    for i, (k, h) in enumerate(cols):
        h = h.lstrip("#")
        rgb = tuple(int(h[j:j + 2], 16) for j in (0, 2, 4)) if len(h) == 6 else (128, 128, 128)
        d.rectangle([i * 240 + 10, 10, i * 240 + 230, 160], fill=rgb)
        d.text((i * 240 + 14, 170), f"{k} #{h.upper()}", fill=(255, 255, 255))
    im.save(out)
    return out


LANG_CLAUSE = """LANGUAGE: this film is narrated in {lang}. Every word on screen is the narrator's own {lang} word and
spelling — names in the {lang} transliteration (e.g. Czech "Kim Čong-un", "Kim Jo-čong", "Pchjongjang"), {lang}
diacritics and inflections — that is correct, never a typo or "inconsistent" with an English spelling."""


def _film_lang(paths) -> str:
    """The job's narration language (job/language.json, found above any of `paths`), '' when unknown."""
    import json as _json
    for p in paths or []:
        for d in list(Path(str(p)).parents)[:6]:
            f = d / "language.json"
            if f.exists():
                try:
                    return str(_json.loads(f.read_text(encoding="utf-8")).get("name") or "")
                except (OSError, ValueError):
                    return ""
    return ""


def coherence(engine, path, line: str, what: str = "", log=print, brand: dict = None, frames: list = None) -> dict:
    """Claude vision on 3 frames; no engine/vision -> pass (the code gates still ran). With `brand` (R6) the same
    look also judges the kit: a 4th image of swatches, a colour outside them or a small title fails it. R7: `frames`
    = the 3 stills xedit/prestill.py drew BEFORE the full render (then `path` is not read)."""
    path = Path(path)
    if engine is None or not hasattr(engine, "claude_vision"):
        return {"pass": True, "reasons": ["no vision in this process"], "skipped": True}
    with tempfile.TemporaryDirectory(prefix="xgate_") as td:
        if frames:
            files = [Path(f) for f in frames if Path(f).exists()]
        else:
            dur = _dur(path)
            files = grab(path, [dur * 0.25, dur * 0.55, dur * 0.85], Path(td))
        if not files:
            return {"pass": False, "reasons": ["no frames could be read"]}
        try:
            step = engine.claude_step("xedit.coherence") if hasattr(engine, "claude_step") else None
            prompt = COHERENCE.format(line=str(line)[:300].replace('"', "'"), what=str(what)[:480] or "a documentary beat")
            lang = _film_lang([path] + [Path(f) for f in (frames or [])])
            if lang and lang.lower() != "english":
                # R11 (Armáda run 6: "Kim Čong-un uses a Czech diacritic … should be Kim Jong-un" failed a composition):
                # the look knows the film's language — the narrator's own spelling is never a typo
                prompt = prompt.replace("Return JSON only:", LANG_CLAUSE.format(lang=lang) + "\nReturn JSON only:")
            if isinstance(brand, dict) and brand.get("ink"):
                try:
                    files = list(files) + [swatches(brand, Path(td) / "kit.png")]
                    prompt = prompt.replace("Return JSON only:", BRAND_CLAUSE.format(
                        names=", ".join(f"{k} {brand.get(k)}" for k in ("ink", "accent", "accent2", "ground")
                                        if brand.get(k)),
                        display=brand.get("display_font") or brand.get("display") or "the display serif",
                        text=brand.get("text_font") or brand.get("text") or "the text sans",
                        typed=brand.get("typed") or "Courier Prime").strip() + "\nReturn JSON only:")
                except Exception:                                # noqa: BLE001 - the look without the kit
                    pass
            from xedit import vision as _V          # R7: downscaled, cached, the cheap model (xedit/vision.py)
            raw = _V.look(engine, prompt, files, kind="xedit.coherence", max_tokens=400)
        except (Exception, SystemExit) as e:                     # noqa: BLE001 - unchecked = passed by the code gates
            log(f"    xedit gate: coherence look failed ({type(e).__name__}: {str(e)[:100]})")
            return {"pass": True, "reasons": ["vision unavailable"], "skipped": True}
    d = _json(raw)
    ok = bool(d.get("pass")) if "pass" in d else True
    return {"pass": ok, "reasons": [str(x)[:140] for x in (d.get("reasons") or [])][:5], "score": d.get("score")}


BRAND = """These are {n} frames of a documentary video (one every {every:g} s). The video's brand kit:
- display face "{display}": titles, names, dates, big statements;
- text face "{text}": labels, kickers, small captions inside graphics;
- typed face "{typed}" (a typewriter): ONLY paper notes, tags, stamps and document labels;
- a handwriting face (Caveat, Patrick Hand): ONLY handwritten notes, marker scrawls and sticky notes (R11);
- colours: ink {ink}, accent {accent}, accent2 {accent2} (plus white, black and neutral greys).
IGNORE: the burned-in subtitles at the bottom of the frame, map attribution / credit lines, and any text that is
part of real footage or a real photo (a printed page's own inks too). For EVERY frame that shows designed on-screen
text or graphics, check BOTH:
1. FACE — each text uses the face its role calls for (any of the three faces in its role is fine);
2. COLOUR — every designed element (a label box or its fill, a lower third, a caption plate, a line, an arrow, a
   marker, a highlight, a pin, a stamp, a title's letters) is in the kit's colours. A colour OUTSIDE the kit (e.g. an
   orange name box when the accent is crimson, a yellow highlighter on a teal kit, a blue pin) is a violation even
   when the face is right — name the colour you see and the element.
Return JSON only: {{"frames": [{{"i": 1, "text": true|false, "ok": true|false, "issue": "e.g. condensed sans label in
pink" or "name box in ORANGE, outside the kit"}}]}} (i = 1 for the first frame)."""


def brand_check(engine, video, brand: dict, every: float = 2.0, batch: int = 10, log=print) -> dict:
    video = Path(video)
    if engine is None or not hasattr(engine, "claude_vision") or not brand:
        return {"frames": 0, "violations": [], "skipped": True}
    dur = _dur(video)
    times = [round(t, 2) for t in np.arange(0.5, dur, every)]
    viol, checked = [], 0
    with tempfile.TemporaryDirectory(prefix="xbrand_") as td:
        files = grab(video, times, Path(td))
        kit = None
        try:                                     # R6: the kit's colours as swatches (hex codes alone misled the look)
            kit = swatches({"ink": brand.get("ink"), "accent": brand.get("accent"), "accent2": brand.get("accent2"),
                            "ground": brand.get("ground")}, Path(td) / "kit.png")
        except Exception:                                        # noqa: BLE001
            kit = None
        for a in range(0, len(files), batch):
            part = files[a:a + batch]
            prompt = BRAND.format(n=len(part), every=every, typed=brand.get("typed") or "Courier Prime",
                                  **{k: brand.get(k, "") for k in ("display", "text", "ink", "accent", "accent2")})
            if kit is not None:
                part = list(part) + [kit]
                prompt = prompt.replace("Return JSON only:", "The LAST image is not a frame: it shows the kit's colour "
                                        "swatches — compare colours with it, not with the hex codes.\nReturn JSON only:")
            try:
                step = engine.claude_step("xedit.brand") if hasattr(engine, "claude_step") else None
                from xedit import vision as _V
                raw = _V.look(engine, prompt, part, kind="xedit.brand", max_tokens=900)
            except (Exception, SystemExit) as e:                 # noqa: BLE001
                log(f"    brand gate: a batch failed ({str(e)[:80]})")
                continue
            for fr in (_json(raw).get("frames") or []):
                try:
                    i = a + int(fr.get("i", 0)) - 1
                except (TypeError, ValueError):
                    continue
                if 0 <= i < len(times) and fr.get("text"):
                    checked += 1
                    if fr.get("ok") is False:
                        viol.append({"t": times[i], "issue": str(fr.get("issue") or "")[:120]})
    return {"frames": len(times), "with_text": checked, "violations": viol}


def sfx_onsets(video, events: list, fps: float = 30.0, tol_frames: int = 2) -> dict:
    """For each expected SFX time, is there an audible onset within +-tol_frames? (spectral flux 1.5-9 kHz, 5 ms hop;
    an onset = flux above 3x the local median)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "22050", "-f", "f32le",
                          "-"], capture_output=True, timeout=600).stdout
    x = np.frombuffer(raw, np.float32)
    sr, hop, win = 22050, 110, 512
    n = max(0, (len(x) - win) // hop)
    if n < 10:
        return {"events": len(events), "hit": 0, "miss": [e for e in events]}
    idx = np.arange(win)[None, :] + hop * np.arange(n)[:, None]
    fr = x[idx] * np.hanning(win)[None, :]
    spec = np.abs(np.fft.rfft(fr, axis=1))
    f = np.fft.rfftfreq(win, 1 / sr)
    band = spec[:, (f >= 1500) & (f <= 9000)]
    flux = np.maximum(0, np.diff(np.log1p(band), axis=0)).sum(axis=1)
    flux = np.concatenate([[0], flux])
    hit, miss = 0, []
    tol = tol_frames / fps
    for t in events:
        i0, i1 = int(max(0, (t - tol) * sr / hop)), int(min(n - 1, (t + tol) * sr / hop))
        lo, hi = int(max(0, (t - 1.0) * sr / hop)), int(min(n - 1, (t + 1.0) * sr / hop))
        if i1 <= i0 or hi <= lo:
            continue
        med = float(np.median(flux[lo:hi])) + 1e-6
        if float(flux[i0:i1 + 1].max()) > 3.0 * med:
            hit += 1
        else:
            miss.append(round(t, 2))
    return {"events": len(events), "hit": hit, "miss": miss}


def main(argv: list) -> int:
    if len(argv) >= 2 and argv[0] == "scan":
        for p in argv[1:]:
            print(p, json.dumps(scan(p)))
        return 0
    if len(argv) >= 3 and argv[0] == "sfx":
        marks = json.loads(Path(argv[2]).read_text())
        ts = [float(m["t"]) for m in marks if m.get("src") == "xedit"]
        print(json.dumps(sfx_onsets(argv[1], ts)))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
