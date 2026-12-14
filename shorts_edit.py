#!/usr/bin/env python3
"""shorts_edit.py — the editor of the Short-form studio: clips + voice + word clock → a finished 9:16 short.

    assemble(job, shots, voice_mp3, words, script, settings, log, dry)
        -> {"master", "ad_cut", "teaser", "poster", "post", "seconds", "loudness", "warnings", "music"}

What it does, in the order it does it (every step cached in <job>/edit/ and reused when its inputs did not change):

  1. the timeline   each shot sits at its t0..t1 on the voice clock; a cut never lands inside a word; speaking clips
                    are aligned to their t0 (frame 0 of the clip = the voice at t0), so lip-sync holds; the clips' own
                    audio is dropped — the voice track is the ONE audio source
  2. segments       one ffmpeg pass per shot: cover-crop to 1080x1920, 30 fps, BT.709; talk shots get the UGC punch-in
                    (1.00 / 1.10 crop, switched only between words — on sentence edges and emphasis words); a 2-frame
                    whip on a cut between a talking shot and an action shot; a missing clip falls back to its keyframe
                    with a slow push, never to a failed video
  3. captions       one ASS file (PlayRes 1080x1920, the bundled fonts): editorial / punch / clean / none, the hook card
                    in the first ≤2.5 s, beat cards, the localised "AI-generated" label, the CTA end card text —
                    burnt in ONE single-input pass (a subtitles filter inside a multi-input graph can hang ffmpeg 8)
  4. sound          voice (in a small real room unless voice_room is "off": shorts_room) + music (Epidemic edit to the
                    exact length → a local shelf → none) ducked under the words + whoosh / pop / riser, mixed here in
                    numpy, then measured and set to −14 LUFS / −1 dBTP
  5. exports        master (video.mp4), ad_cut (≤30 s: hook + best proof/value + product + CTA), teaser (≤15 s:
                    hook + product + CTA) — cut on beat edges with 40 ms audio fades; poster.jpg; post.txt

Every ffmpeg call has a timeout and writes to a temporary name first; every output is verified by its frame count and
length, not by ffmpeg's exit code (a concat can exit 0 with a truncated video).

    python shorts_edit.py <job folder> [--dry]          re-run the edit of one short
"""

import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

import numpy as np

import shorts_common as sc

HERE = Path(__file__).resolve().parent
FONT_DIR = HERE / "assets" / "fonts"
MUSIC_DIR = HERE / "assets" / "music"
SFX_DIR = HERE / "assets" / "sfx"
W, H, FPS = sc.W, sc.H, sc.FPS
SR = 48000
SPF = SR // FPS                     # audio samples per video frame (1600)
SAFE = (90, 560, 990, 1500)         # x0, y0, x1, y1 — every caption, card and label stays inside
MAX_LINE_W = 840                    # a caption line's width (the safe zone is 900; a little air on both sides)
VERSION = "edit-4"                  # part of every cache signature: bump it when the output of a step changes (4: cuts in the voice's pauses, 10-16)
AUDIO_VERSION = "audio-1"           # the sound only (the room on the voice): re-mixes, never re-renders the pictures
BEAT_CARD_ROLES = ("cta",)          # beats whose on_screen text gets a card over the spoken captions
MIN_SEG_F = 6                       # a shot shorter than this many frames is merged into the one before it

DEFAULTS = {
    "caption_style": "editorial",   # editorial | punch | clean | none
    "caption_accent": "#26F3ED",    # punch: the keyword's colour (the reference's cyan)
    "music": True, "music_track": "", "music_mood": "",
    "music_db": -21.0,              # the bed under speech, in dB against the voice's loudness
    "duck_db": 5.0,                 # how much higher the bed sits between sentences
    "sfx": True, "sfx_db": -18.0,
    # ai_label off: the platform's own AI toggle discloses it — a burned-in label spoils the frame (Robin, 10-11)
    # hook_card off: one layer of text, like the references — Robin removed the card over the first words (10-12)
    "ai_label": False, "whip": True, "punch_in": True, "hook_card": False, "beat_cards": True,
    "end_card": False, "end_card_s": 1.5,
    "exports": ["master", "ad_cut", "teaser"], "ad_cut_s": 30.0, "teaser_s": 15.0,
    "crf": 19, "preset": "medium", "lufs": -14.0, "true_peak": -1.0,
    # the voice as if recorded on a phone in a small real kitchen (shorts_room): off | light ("A little") | more
    "voice_room": "light",
    # classic: full-frame shots, captions mid-frame | fire: split blocks with a white paper panel, real objects and
    # motion graphics, Instrument Serif captions (shorts_fire.py, Robin 2026-10-13)
    "look": "classic",
}

# the "AI-generated" label in the script's language (EU AI Act Art. 50, NY GBL §396-b, TikTok/Meta/YouTube rules)
AI_LABELS = {
    "en": "AI-generated", "de": "KI-generiert", "cs": "Generováno AI", "sk": "Generované AI",
    "pl": "Wygenerowane przez AI", "es": "Generado con IA", "fr": "Généré par IA", "it": "Generato con IA",
    "pt": "Gerado por IA", "nl": "AI-gegenereerd", "sv": "AI-genererat", "da": "AI-genereret", "no": "KI-generert",
    "fi": "Tekoälyn luoma", "hu": "MI által generált", "ro": "Generat cu IA", "tr": "Yapay zekâ ile üretildi",
    "el": "Δημιουργήθηκε με ΤΝ", "ru": "Создано ИИ", "uk": "Створено ШІ", "hr": "Generirano umjetnom inteligencijom",
    "sl": "Ustvarjeno z UI", "lt": "Sukurta DI", "lv": "Radīts ar MI", "et": "Tehisintellekti loodud",
    "bg": "Генерирано с ИИ",
    # languages the Short-form page offers whose letters no bundled face has: libass draws them with a system font
    "ja": "AI生成", "ko": "AI 생성", "zh": "AI生成", "hi": "एआई द्वारा निर्मित", "ar": "تم إنشاؤه بالذكاء الاصطناعي",
    "id": "Dibuat dengan AI", "vi": "Được tạo bằng AI",
}
AD_TAGS = {"de": "#Werbung", "cs": "#reklama", "sk": "#reklama", "pl": "#reklama", "es": "#publicidad",
           "fr": "#publicité", "it": "#pubblicità", "pt": "#publicidade", "nl": "#advertentie", "sv": "#reklam",
           "da": "#reklame", "no": "#reklame", "fi": "#mainos", "hu": "#hirdetés", "ro": "#publicitate"}
LANG_CODES = {
    "english": "en", "german": "de", "deutsch": "de", "czech": "cs", "čeština": "cs", "cestina": "cs", "slovak": "sk",
    "polish": "pl", "polski": "pl", "spanish": "es", "español": "es", "french": "fr", "français": "fr",
    "italian": "it", "portuguese": "pt", "dutch": "nl", "swedish": "sv", "danish": "da", "norwegian": "no",
    "finnish": "fi", "hungarian": "hu", "romanian": "ro", "turkish": "tr", "greek": "el", "russian": "ru",
    "ukrainian": "uk", "croatian": "hr", "slovenian": "sl", "lithuanian": "lt", "latvian": "lv", "estonian": "et",
    "bulgarian": "bg", "japanese": "ja", "korean": "ko", "chinese": "zh", "hindi": "hi", "arabic": "ar",
    "indonesian": "id", "vietnamese": "vi",
}
# letters the bundled caption faces must carry (German, Czech, Polish, Spanish, French + the usual punctuation)
REQUIRED_GLYPHS = ("ÄÖÜäöüß ĚŠČŘŽÝÁÍÉŮÚŇŤĎěščřžýáíéůúňťď ĄĆĘŁŃÓŚŹŻąćęłńóśźż ÑñÁáÉéÍíÓóÚú¿¡ "
                   "ÀÂÆÇÈÊËÎÏÔŒÙÛŸàâæçèêëîïôœùûÿ «»„“”‘’–—…€$%0123456789?!.,:;'\"()")


class EditError(RuntimeError):
    """The edit could not make the master video; the message says why in plain words."""


# ── small helpers ──────────────────────────────────────────────────────────────
def _f(t: float) -> int:
    """Seconds → the nearest frame index on the 30 fps grid."""
    return int(round(float(t) * FPS))


_BOOLS = ("music", "sfx", "ai_label", "whip", "punch_in", "hook_card", "beat_cards", "end_card")
_NUMS = ("music_db", "duck_db", "sfx_db", "end_card_s", "ad_cut_s", "teaser_s", "crf", "lufs", "true_peak")


def _cfg(settings) -> dict:
    """The edit's settings: the batch's own over DEFAULTS, with "false"/"0" strings and bad numbers made safe."""
    cfg = dict(DEFAULTS)
    for k, v in (settings or {}).items() if isinstance(settings, dict) else ():
        if v is not None:
            cfg[k] = v
    for k in _BOOLS:
        v = cfg.get(k)
        if isinstance(v, str):
            cfg[k] = v.strip().lower() not in ("", "0", "false", "off", "no", "none")
        else:
            cfg[k] = bool(v)
    for k in _NUMS:
        try:
            x = float(cfg.get(k))
            cfg[k] = x if math.isfinite(x) else DEFAULTS[k]
        except (TypeError, ValueError):
            cfg[k] = DEFAULTS[k]
    cfg["crf"] = int(min(28, max(14, cfg["crf"])))
    if str(cfg.get("preset") or "") not in ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow",
                                            "slower", "veryslow"):
        cfg["preset"] = DEFAULTS["preset"]
    cfg["voice_room"] = _room(cfg.get("voice_room"))
    cfg["look"] = "fire" if str(cfg.get("look") or "").strip().lower() == "fire" else "classic"
    cfg["caption_style"] = str(cfg.get("caption_style") or "editorial").strip().lower()
    if cfg["caption_style"] not in ("editorial", "punch", "clean", "none"):
        cfg["caption_style"] = "editorial"
    ex = cfg.get("exports")
    if isinstance(ex, str):
        ex = [x.strip() for x in ex.split(",") if x.strip()]
    cfg["exports"] = [str(x) for x in ex] if isinstance(ex, (list, tuple)) else list(DEFAULTS["exports"])
    return cfg


def _room(v) -> str:
    try:
        import shorts_room
        return shorts_room.choice(v, DEFAULTS["voice_room"])
    except Exception:                                       # noqa: BLE001 - no room module: the voice as it is
        return "off"


def _sig(obj) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, default=str, ensure_ascii=False).encode("utf-8")).hexdigest()[:20]


def _stat(p) -> list:
    """What a cache signature records about a file: its name, size and modification second."""
    try:
        st = Path(p).stat()
        return [Path(p).name, st.st_size, int(st.st_mtime)]
    except OSError:
        return [str(p), 0, 0]


def _sigfile(edit: Path, out: Path) -> Path:
    return edit / (out.name + ".sig")


def _fresh(edit: Path, out: Path, sig: str) -> bool:
    try:
        return out.is_file() and out.stat().st_size > 0 and _sigfile(edit, out).read_text(encoding="utf-8").strip() == sig
    except OSError:
        return False


def _stamp(edit: Path, out: Path, sig: str) -> None:
    f = _sigfile(edit, out)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(sig, encoding="utf-8")
    tmp.replace(f)


def _unstamp(edit: Path, out: Path) -> None:
    try:
        _sigfile(edit, out).unlink()
    except OSError:
        pass


def _threads() -> list:
    n = str(os.environ.get("FRONTIER_FFMPEG_THREADS") or "").strip()
    return ["-threads", n] if n.isdigit() and int(n) > 0 else []


def _readable(p: Path) -> bool:
    """The file can be read to its end (an iCloud-evicted or half-synced file times out or fails here, not mid-render)."""
    try:
        with open(p, "rb") as fh:
            while fh.read(4 << 20):
                pass
        return True
    except OSError:
        return False


def _run(cmd: list, timeout: float, cwd=None, binary: bool = False):
    try:
        if binary:
            return subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=str(cwd) if cwd else None)
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                              cwd=str(cwd) if cwd else None)
    except subprocess.TimeoutExpired:
        raise EditError(f"{Path(cmd[0]).name} gave no answer within {int(timeout)} s")
    except OSError as e:
        raise EditError(f"{Path(cmd[0]).name} could not start ({e}) — is ffmpeg installed?")


def _ffmpeg(args: list, out: Path, timeout: float, what: str, log, cwd=None, verify=None, tries: int = 2) -> Path:
    """One ffmpeg pass writing `out` through a temporary file: on success (exit 0, a file, and `verify(tmp)` returning
    no complaint) the file is moved into place; on failure the half-written file is deleted and the pass tried again."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}.part{out.suffix}")
    err = ""
    for attempt in range(max(1, tries)):
        try:
            tmp.unlink()
        except OSError:
            pass
        cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y"] + args + [str(tmp)]
        try:
            r = _run(cmd, timeout, cwd)
            if r.returncode != 0:
                # libass lists every non-font file in the fonts folder as an error; the real reason comes after
                lines = [ln for ln in (r.stderr or "").strip().splitlines()
                         if ln.strip() and "memory font" not in ln and "fontselect" not in ln]
                err = (lines[-1] if lines else f"exit {r.returncode}")[-300:]
            elif not tmp.is_file() or tmp.stat().st_size == 0:
                err = "ffmpeg wrote nothing"
            else:
                err = verify(tmp) if verify else ""
                if not err:
                    try:
                        tmp.replace(out)
                        return out
                    except OSError as e:                    # Windows: the old file is open in a player
                        err = f"cannot replace {out.name} ({e.strerror or e}) — is it open somewhere?"
        except EditError as e:
            err = str(e)
        try:
            tmp.unlink()
        except OSError:
            pass
        if attempt + 1 < tries:
            log(f"edit: {what} failed ({err}) — trying once more")
    raise EditError(f"{what} failed: {err}")


def _probe(path: Path, timeout: float = 60) -> dict:
    """{"dur", "w", "h", "fps", "frames", "space", "video", "audio"} of a media file ({} when unreadable)."""
    cmd = ["ffprobe", "-v", "error", "-show_entries",
           "stream=codec_type,width,height,avg_frame_rate,r_frame_rate,nb_frames,duration,color_space,pix_fmt"
           ":format=duration", "-of", "json", str(path)]
    try:
        r = _run(cmd, timeout)
        d = json.loads(r.stdout or "{}") if r.returncode == 0 else {}
    except (EditError, ValueError):
        return {}
    out = {"video": False, "audio": False, "dur": 0.0}
    try:
        out["dur"] = float((d.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        pass
    for s in d.get("streams") or []:
        if s.get("codec_type") == "video" and not out["video"]:
            out["video"] = True
            out["w"], out["h"] = int(s.get("width") or 0), int(s.get("height") or 0)
            out["space"] = str(s.get("color_space") or "")
            out["pix_fmt"] = str(s.get("pix_fmt") or "")
            for key in ("avg_frame_rate", "r_frame_rate"):
                try:
                    a, b = str(s.get(key) or "0/1").split("/")
                    if float(b) and float(a):
                        out["fps"] = float(a) / float(b)
                        break
                except ValueError:
                    continue
            try:
                out["vdur"] = float(s.get("duration") or 0)
            except (TypeError, ValueError):
                out["vdur"] = 0.0
        elif s.get("codec_type") == "audio":
            out["audio"] = True
    if out["video"] and not out["dur"]:
        out["dur"] = out.get("vdur") or 0.0
    return out


def _count_frames(path: Path, timeout: float = 120) -> int:
    """Video packets in a file — its true frame count (a truncated join shows here, whatever ffmpeg's exit code was)."""
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
           "stream=nb_read_packets", "-of", "csv=p=0", str(path)]
    try:
        r = _run(cmd, timeout)
        return int((r.stdout or "0").strip().split(",")[0] or 0)
    except (EditError, ValueError):
        return 0


def _expect_frames(n: int, w: int = W, h: int = H):
    """A verify() for _ffmpeg: the video has exactly n frames of w x h."""
    def check(p: Path) -> str:
        got = _count_frames(p)
        if got != n:
            return f"{got} frames instead of {n}"
        pr = _probe(p)
        if (pr.get("w"), pr.get("h")) != (w, h):
            return f"{pr.get('w')}x{pr.get('h')} instead of {w}x{h}"
        return ""
    return check


def _filter_path(p: Path) -> str:
    """A path as a filter option value: forward slashes, then escaped for the option parser and the graph parser."""
    s = str(p).replace("\\", "/")
    for ch in ("\\", "'", ":"):
        s = s.replace(ch, "\\" + ch)
    for ch in ("\\", "'", "[", "]", ",", ";"):
        s = s.replace(ch, "\\" + ch)
    return s


def _fontsdir_opt() -> str:
    """libass' fontsdir option: Frontier's bundled fonts (the folder make_video._FONTSDIR names), escaped for any path."""
    return f":fontsdir={_filter_path(FONT_DIR)}" if FONT_DIR.is_dir() else ""


_COLOR_OUT = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
_SETPARAMS = "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"


def _enc_inter(n_frames: int) -> list:
    """Intermediate encode: near-lossless, no B-frames, identical settings for every segment (so the concat demuxer
    joins them without a parameter change mid-stream)."""
    return (["-an", "-sn", "-dn", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-bf", "0", "-g", "30",
             "-profile:v", "high", "-level:v", "4.2", "-pix_fmt", "yuv420p", "-r", str(FPS), "-frames:v", str(n_frames)]
            + _COLOR_OUT + _threads() + ["-f", "mp4"])


# ── fonts: metrics, measuring, glyph coverage (no fontTools needed at run time) ─
class Face:
    """A bundled font file: its family name for ASS, the metrics libass sizes it by, and a PIL measurer."""

    def __init__(self, file: str, family: str, bold: bool = False, italic: bool = False):
        self.file, self.family, self.bold, self.italic = file, family, bold, italic
        self.path = FONT_DIR / file
        self._tables = None
        self._pil = None
        self._cmap = None

    @property
    def ok(self) -> bool:
        return self.path.is_file()

    def _read_tables(self) -> dict:
        if self._tables is None:
            data = self.path.read_bytes()
            n = struct.unpack(">H", data[4:6])[0]
            t = {}
            for i in range(n):
                tag, _chk, off, ln = struct.unpack(">4sIII", data[12 + 16 * i: 28 + 16 * i])
                t[tag.decode("latin-1")] = data[off:off + ln]
            self._tables = t
        return self._tables

    def metrics(self) -> dict:
        t = self._read_tables()
        upem = struct.unpack(">H", t["head"][18:20])[0]
        asc, desc = struct.unpack(">hh", t["hhea"][4:8])
        os2 = t["OS/2"]
        win_a, win_d = struct.unpack(">HH", os2[74:78])
        cap = struct.unpack(">h", os2[88:90])[0] if len(os2) >= 90 and struct.unpack(">H", os2[0:2])[0] >= 2 else 0
        return {"upem": upem, "asc": asc, "desc": desc, "win": (win_a + win_d) or (asc - desc) or upem,
                "cap": cap or int(upem * 0.7)}

    def ass_size(self, cap_px: float) -> float:
        """The ASS Fontsize that gives capitals `cap_px` tall (libass sizes a face by usWinAscent + usWinDescent)."""
        m = self.metrics()
        return cap_px * m["win"] / m["cap"]

    def line_h(self, ass_size: float) -> float:
        m = self.metrics()
        return ass_size * (m["asc"] - m["desc"]) / m["win"]

    def width(self, text: str, ass_size: float, spacing: float = 0.0) -> float:
        """Pixel advance of `text` at an ASS size, measured with the font itself (200 px reference, scaled)."""
        if self._pil is None:
            from PIL import ImageFont
            self._pil = ImageFont.truetype(str(self.path), 200)
        m = self.metrics()
        em = ass_size * m["upem"] / m["win"]
        cps = self.cmap()
        own = "".join(ch for ch in text if ord(ch) in cps or ch.isspace())
        w = self._pil.getlength(own) * em / 200.0 if own else 0.0
        # letters this face lacks (Japanese, Chinese, Korean, Devanagari, Arabic …) are drawn by a system font that
        # libass sizes by the same ASS size: a full-width glyph ≈ 0.75 of it, any other ≈ 0.55 (erring wide)
        for ch in text:
            if not (ord(ch) in cps or ch.isspace()):
                w += ass_size * (0.75 if _wide(ch) else 0.55)
        return w + spacing * max(0, len(text) - 1)

    def cmap(self) -> set:
        """Every code point the font maps to a glyph (cmap formats 4 and 12)."""
        if self._cmap is not None:
            return self._cmap
        t = self._read_tables()["cmap"]
        n = struct.unpack(">H", t[2:4])[0]
        subs = []
        for i in range(n):
            pid, eid, off = struct.unpack(">HHI", t[4 + 8 * i: 12 + 8 * i])
            fmt = struct.unpack(">H", t[off:off + 2])[0]
            subs.append(((pid, eid, fmt), off))
        rank = {12: 0, 4: 1}
        subs = sorted((s for s in subs if s[0][2] in rank and s[0][0] in (0, 3)), key=lambda s: rank[s[0][2]])
        cps = set()
        if subs:
            (pid, eid, fmt), off = subs[0]
            if fmt == 12:
                ng = struct.unpack(">I", t[off + 12: off + 16])[0]
                for g in range(ng):
                    a, b, gid = struct.unpack(">III", t[off + 16 + 12 * g: off + 28 + 12 * g])
                    if gid or a < b:
                        cps.update(range(a if gid else a + 1, b + 1))
            else:
                seg = struct.unpack(">H", t[off + 6: off + 8])[0] // 2
                ends = struct.unpack(f">{seg}H", t[off + 14: off + 14 + 2 * seg])
                p = off + 16 + 2 * seg
                starts = struct.unpack(f">{seg}H", t[p: p + 2 * seg])
                deltas = struct.unpack(f">{seg}h", t[p + 2 * seg: p + 4 * seg])
                ro_at = p + 4 * seg
                ros = struct.unpack(f">{seg}H", t[ro_at: ro_at + 2 * seg])
                for i in range(seg):
                    if starts[i] == 0xFFFF:
                        continue
                    for c in range(starts[i], ends[i] + 1):
                        if ros[i] == 0:
                            gid = (c + deltas[i]) & 0xFFFF
                        else:
                            at = ro_at + 2 * i + ros[i] + 2 * (c - starts[i])
                            gid = struct.unpack(">H", t[at:at + 2])[0] if at + 2 <= len(t) else 0
                            gid = (gid + deltas[i]) & 0xFFFF if gid else 0
                        if gid:
                            cps.add(c)
        self._cmap = cps
        return cps

    def missing(self, text: str) -> str:
        cps = self.cmap()
        return "".join(sorted({ch for ch in text if not ch.isspace() and ord(ch) not in cps}))


def _first_face(*cands) -> Face:
    for c in cands:
        f = Face(*c)
        if f.ok:
            return f
    return Face(*cands[-1])


# the faces of the four caption styles; a better serif italic (Instrument Serif, OFL) is used as soon as it is bundled
FACES = {
    "sans": _first_face(("Inter-Bold.ttf", "Inter", True, False)),
    "semi": _first_face(("Inter-SemiBold.ttf", "Inter SemiBold", False, False), ("Inter-Bold.ttf", "Inter", True, False)),
    "serif_i": _first_face(("InstrumentSerif-Italic.ttf", "Instrument Serif", False, True),
                           ("Lora-Italic.ttf", "Lora", False, True),
                           ("EB-Garamond-Italic.ttf", "EB Garamond", False, True)),
    "heavy": _first_face(("Anton-Regular.ttf", "Anton", False, False), ("BebasNeue.ttf", "Bebas Neue", False, False)),
}


def fonts_report(text: str = REQUIRED_GLYPHS) -> dict:
    """{face key: missing characters} for the faces the captions use — empty strings mean full coverage."""
    out = {}
    for k, f in FACES.items():
        out[k] = f.missing(text) if f.ok else "(file missing)"
    return out


# ── language, label, post ──────────────────────────────────────────────────────
def lang_code(language) -> str:
    s = str(language or "").strip().lower()
    if not s:
        return "en"
    if s in LANG_CODES:
        return LANG_CODES[s]
    s2 = re.split(r"[-_ (]", s)[0]
    if s2 in AI_LABELS or len(s2) == 2:
        return s2
    return LANG_CODES.get(s2, "en")


def ai_label(language) -> str:
    """The burnt-in disclosure for a script language ("German" / "de" / "de-DE" → "KI-generiert"); English otherwise."""
    return AI_LABELS.get(lang_code(language), AI_LABELS["en"])


def _hashtag(t) -> str:
    t = re.sub(r"\s+", "", str(t or "")).strip()
    t = t.lstrip("#")
    return f"#{t}" if t else ""


def post_text(script: dict, settings: dict = None) -> str:
    """post.txt: the caption, the hashtags, and the disclosure line (#ad when the CTA sells through a shop or a link,
    always the AI disclosure in the script's language)."""
    script, cfg = script or {}, _cfg(settings)
    post = script.get("post") or {}
    lang = lang_code(script.get("language") or cfg.get("language"))
    caption = str(post.get("caption") or script.get("title") or "").strip()
    tags, seen = [], set()
    raw = post.get("hashtags") or []
    if isinstance(raw, str):
        raw = re.split(r"[\s,]+", raw)
    for t in raw:
        h = _hashtag(t)
        if h and h.lower() not in seen:
            seen.add(h.lower())
            tags.append(h)
    cta = cfg.get("cta") if isinstance(cfg.get("cta"), dict) else {}
    is_ad = str(cta.get("kind") or "").lower() in ("shop", "url") or bool(cfg.get("affiliate") or cfg.get("paid"))
    disc = str(post.get("disclosure") or "").strip()
    parts = [p.strip() for p in re.split(r"\s*[·|]\s*", disc) if p.strip()]
    low = " ".join(parts).lower()
    if is_ad:
        add = []
        if "#ad" not in low.split() and "#ad" not in low:
            add.append("#ad")
        local = AD_TAGS.get(lang)
        if local:
            # the brief's line already names it as a word ("Werbung · KI-generiert"): that word becomes the hashtag,
            # instead of "#Werbung · Werbung" side by side
            same = [k for k, p in enumerate(parts) if p.lstrip("#").lower() == local.lstrip("#").lower()]
            if same:
                parts[same[0]] = local
            elif local.lower() not in low:
                add.append(local)
        parts = add + parts
    label = ai_label(lang)
    if not re.search(r"\b(ai|ki|ia|ии|ші)\b|generated|generiert|generován|generowan|generad|généré|generat|gerado|"
                     r"gegenereerd|genereret|genererat|generert|umělou|sztuczn|künstlich|ai生成|ai 생성|生成|생성|"
                     r"निर्मित|الذكاء|dibuat dengan|được tạo", " ".join(parts).lower()):
        parts.append(label)
    lines = [caption] if caption else []
    if tags:
        lines.append(" ".join(tags[:12]))
    lines.append(" · ".join(parts))
    return "\n\n".join(lines).strip() + "\n"


# ── the word clock ─────────────────────────────────────────────────────────────
_CLOSERS = set(".,!?;:…»)]\"'”’%。、，．！？：；」』）】》")


def clean_words(words) -> list:
    """The spoken words only, sorted: ElevenLabs v4 audio tags ([excited], [softly laughs]) and pause marks (<break/>,
    <#0.6#>) removed, stray punctuation glued to the word before it, broken times repaired. A "[" or "<" that does not
    close within 8 words is no tag: its words are kept (the studio's word clock keeps them too) — it never swallows the
    rest of the captions."""
    out, held, closer = [], [], ""

    def add(txt, t0, t1):
        txt = re.sub(r"[\[\]<>]", "", txt).strip()     # a lone bracket of a broken tag is not shown
        if not txt:
            return
        if not re.search(r"\w", txt):
            if out and all(ch in _CLOSERS for ch in txt):
                out[-1]["w"] += txt
            return
        t0 = max(0.0, t0)
        out.append({"w": txt, "t0": t0, "t1": max(t1, t0 + 0.02)})

    def give_back():
        for a, b, x in held:
            add(x, a, b)

    for w in words or []:
        try:
            t0, t1 = float(w.get("t0")), float(w.get("t1"))
        except (TypeError, ValueError, AttributeError):
            continue
        if not (math.isfinite(t0) and math.isfinite(t1)):
            continue
        txt = str(w.get("w") or "")
        if closer:                                          # inside a tag that spans several words
            if closer not in txt:
                held.append((t0, t1, txt))
                if len(held) > 8:
                    give_back()
                    held, closer = [], ""
                continue
            txt, held, closer = txt.split(closer, 1)[1], [], ""
        txt = re.sub(r"\[[^\]]*\]|<[^>]*>", "", txt)
        opens = [i for i in (txt.find("["), txt.find("<")) if i >= 0]
        if opens:
            k = min(opens)
            closer = "]" if txt[k] == "[" else ">"
            add(txt[:k], t0, t1)
            held = [(t0, t1, txt[k + 1:])]
            continue
        add(txt, t0, t1)
    if held:                                                # a "[" left open at the very end: words, not a tag
        give_back()
    out.sort(key=lambda x: x["t0"])
    return out


def _ends_sentence(w: str) -> bool:
    return bool(re.search(r"[.!?…。！？．]+[\"'”’»)」』）】》]*$", w or ""))


def _ends_clause(w: str) -> bool:
    return bool(re.search(r"[,;:–—、，；：]+[\"'”’»)」』）】》]*$", w or ""))


# ── scripts written without spaces (Japanese, Chinese) ─────────────────────────
# the word clock splits on spaces, so a Japanese or Chinese "word" is a whole clause: for the captions it is cut into
# short glued pieces; letters no bundled face has are drawn by a system font, so their width is estimated
_NO_LINE_START = set("。、，．！？：；」』）】》〉…‥ー・ゃゅょっぁぃぅぇぉャュョッァィゥェォ々")
WIDE_PIECE = 6                      # characters per caption piece of a script without spaces
WIDE_CARD = 12                      # characters per caption card of such a script


def _wide(ch: str) -> bool:
    return unicodedata.east_asian_width(ch) in ("W", "F")


def _wide_pieces(text: str, size: int = WIDE_PIECE) -> list:
    """[(piece, glued)] of one token: a token mostly of full-width letters and longer than `size` is cut every `size`
    characters (never before closing punctuation or a small kana); any other token is one piece."""
    text = str(text or "")
    if len(text) <= size or sum(1 for ch in text if _wide(ch)) * 2 < len(text):
        return [(text, False)]
    pieces, cur = [], ""
    for ch in text:
        if len(cur) >= size and ch not in _NO_LINE_START:
            pieces.append(cur)
            cur = ""
        cur += ch
    if cur:
        pieces.append(cur)
    return [(p, k > 0) for k, p in enumerate(pieces)]


def _caption_words(words: list) -> list:
    """The word clock as caption pieces: long tokens of a script without spaces are cut into glued pieces, each timed
    by its share of the token's letters (everything else passes through unchanged)."""
    out = []
    for w in words:
        parts = _wide_pieces(w["w"])
        if len(parts) == 1:
            out.append(w)
            continue
        n, pos = len(w["w"]), 0
        for p, glued in parts:
            a = w["t0"] + (w["t1"] - w["t0"]) * pos / n
            pos += len(p)
            b = w["t0"] + (w["t1"] - w["t0"]) * pos / n
            d = dict(w, w=p, t0=round(a, 3), t1=round(max(b, a + 0.02), 3))
            if glued:
                d["glue"] = True
            out.append(d)
    return out


def _inside_word(t: float, words: list, margin: float = 0.03):
    """The word whose inside (its edges excluded by `margin`) holds second t, else None."""
    for w in words:
        if w["t0"] + margin < t < w["t1"] - margin:
            return w
        if w["t0"] > t:
            break
    return None


def _safe_cut(t: float, words: list, lo: float, hi: float) -> float:
    """A cut near t that lands between words: a cut inside a word moves to the nearer edge of that word."""
    w = _inside_word(t, words)
    if w is not None:
        t = w["t0"] if (t - w["t0"]) <= (w["t1"] - t) else w["t1"]
    t = min(max(t, lo), hi)
    f = _f(t)
    # the frame grid can push it back inside a word: try the frames around it
    for cand in (f, f - 1, f + 1, f - 2, f + 2):
        if lo <= cand / FPS <= hi and _inside_word(cand / FPS, words) is None:
            return cand / FPS
    return f / FPS


# ── the timeline ───────────────────────────────────────────────────────────────
def _emph_tokens(items) -> set:
    """Normalised emphasis words. A string is one entry (never its letters); one-letter tokens are dropped (they are
    what a string turned into a list of characters leaves behind)."""
    if isinstance(items, str):
        items = [items]
    toks = set()
    for e in items or []:
        for part in str(e).split():
            n = sc.norm_word(part)
            if len(n) >= 2:
                toks.add(n)
    return toks


def _punch(seg_t0: float, seg_t1: float, words: list, emph: set, start_zoomed: bool) -> tuple:
    """(ranges, end state) — where a talk segment sits at the 1.10 punch-in, in seconds from the segment's start.
    The framing switches only between two words: after a sentence ends, or right before an emphasis word, at least
    1.2 s after the last switch and 0.8 s before the segment ends."""
    ws = [w for w in words if seg_t0 <= (w["t0"] + w["t1"]) / 2 < seg_t1]
    switches, last = [], seg_t0
    if seg_t1 - seg_t0 >= 2.0 and len(ws) >= 3:
        for k in range(1, len(ws)):
            prev, cur = ws[k - 1], ws[k]
            if not (_ends_sentence(prev["w"]) or sc.norm_word(cur["w"]) in emph):
                continue
            a, b = prev["t1"], max(prev["t1"], cur["t0"])
            mid = (a + b) / 2
            cands = sorted(range(int(math.floor(a * FPS)) - 1, int(math.ceil(b * FPS)) + 2), key=lambda f: abs(f / FPS - mid))
            ft = next((f / FPS for f in cands if _inside_word(f / FPS, ws) is None), None)
            if ft is None or ft - last < 1.2 or seg_t1 - ft < 0.8:
                continue
            switches.append(ft)
            last = ft
    ranges, zoomed, start = [], start_zoomed, seg_t0
    for ft in switches:
        if zoomed:
            ranges.append((start, ft))
        else:
            start = ft
        zoomed = not zoomed
    if zoomed:
        ranges.append((start, seg_t1))
    return [(round(a - seg_t0, 4), round(b - seg_t0, 4)) for a, b in ranges if b - a > 0.05], zoomed


def _cuts_in_pauses(shots: list, raw_words: list, words: list) -> dict:
    """{shot n: the second its cut goes} — right before the first word of its line, inside the voice's real pause.
    The shots were timed on the aligner's clock (raw_words); `words` is that clock with its clause edges re-read
    from the sound (sc.refine_edges): same words, same order, truer edges (Robin 10-16: the first word of a new
    sentence was heard on the shot before)."""
    out = {}
    if not raw_words or len(raw_words) != len(words):
        return out
    for s in sorted(shots or [], key=lambda s: float(s.get("t0") or 0))[1:]:
        try:
            t = float(s.get("t0"))
        except (TypeError, ValueError):
            continue
        k = next((i for i, w in enumerate(raw_words) if float(w["t0"]) >= t - 0.02), None)
        if not k:
            continue
        # 0.1 s into the pause before the word: a soft first sound ("H", "S", "F") sits under the pause level
        a1, b0 = float(words[k - 1]["t1"]), float(words[k]["t0"])
        new = max(a1 + 0.03, b0 - 0.10) if b0 - a1 > 0.06 else (a1 + b0) / 2
        if abs(new - t) <= 0.6:
            out[s.get("n")] = round(new, 3)
    return out


def _speech_at(db, thr: float, t: float) -> bool:
    """True when second t of the voice is inside a word (louder than the pause level by 6 dB around it)."""
    i = int(round(t * 100))
    win = db[max(0, i - 2): i + 3]
    return bool(len(win)) and float(win.min()) > thr + 6.0


def plan_timeline(shots: list, words: list, total: float, media: dict, cfg: dict, emph_by_beat: dict = None,
                  cut_at: dict = None, exact_cuts: bool = False) -> dict:
    """The edit decision list (pure — no files are touched; `media` holds what _resolve_media found per shot n).
    `cut_at` {shot n: seconds} moves a shot's cut onto the voice's pause (_cuts_in_pauses); its clip stays in sync.
    `exact_cuts`: the shots' own starts are the cuts (the Flow clock: each shot is a take, joined where its sound ends —
    snapping to the word clock there could only move a cut into a word).

    Returns {"total_f", "segments": [...], "warnings": [...]}; a segment is {"i", "n", "shot", "type", "role", "beat",
    "speaking", "f0", "f1", "t0", "t1", "src", "kind", "offset", "retime", "punch", "whip_in", "whip_out", ...}."""
    cfg = _cfg(cfg)
    cut_at = cut_at or {}
    warns = []
    total_f = max(1, _f(total))
    total = total_f / FPS
    good = []
    for s in sorted(shots or [], key=lambda s: float(s.get("t0") or 0)):
        try:
            t0, t1 = float(s.get("t0")), float(s.get("t1"))
        except (TypeError, ValueError):
            warns.append(f"shot {s.get('n')}: no times — left out")
            continue
        if not (math.isfinite(t0) and math.isfinite(t1)) or t1 <= t0:
            warns.append(f"shot {s.get('n')}: empty time span — left out")
            continue
        if t0 >= total - MIN_SEG_F / FPS:
            warns.append(f"shot {s.get('n')}: starts after the voice ends — left out")
            continue
        good.append(s)
    if not good:
        raise EditError("no usable shots to cut")
    starts = [0]
    kept = [good[0]]
    for s in good[1:]:
        if exact_cuts:
            c = _f(float(s["t0"]))
        else:
            c = _f(_safe_cut(float(cut_at.get(s.get("n"), s["t0"])), words, 0.0, total))
        if c - starts[-1] < MIN_SEG_F or total_f - c < MIN_SEG_F:
            warns.append(f"shot {s.get('n')}: under {MIN_SEG_F} frames once cut — merged into shot {kept[-1].get('n')}")
            continue
        starts.append(c)
        kept.append(s)
    segs = []
    prev_speaking_end_zoomed = None
    for i, s in enumerate(kept):
        f0, f1 = starts[i], (starts[i + 1] if i + 1 < len(kept) else total_f)
        t0, t1 = f0 / FPS, f1 / FPS
        stype = str(s.get("type") or "talk")
        speaking = stype in sc.SPEAKING
        m = (media or {}).get(s.get("n")) or {}
        need = (f1 - f0) / FPS
        offset = t0 - float(s.get("t0")) + float(s.get("sync_offset") or 0.0)
        seg = {"i": i + 1, "n": s.get("n"), "type": stype, "role": str(s.get("role") or "").lower(),
               "beat": s.get("beat"), "speaking": speaking, "f0": f0, "f1": f1, "t0": round(t0, 4), "t1": round(t1, 4),
               "src": m.get("path", ""), "kind": m.get("kind", "standin"), "offset": round(offset, 4), "retime": 1.0,
               "punch": [], "whip_in": False, "whip_out": False, "text": s.get("line") or "",
               "on_screen": s.get("on_screen") or "", "product": s.get("product") or "none",
               "sfx": str(s.get("sfx") or "").lower(), "matrix": m.get("matrix", "auto"), "note": m.get("note", ""),
               "bg": m.get("bg", "")}
        if seg["kind"] == "video":
            avail = float(m.get("dur") or 0) - max(0.0, offset)
            if avail < need - 0.5 / FPS:
                if not speaking and avail > 0 and need / avail <= 1.3:
                    seg["retime"] = round(need / avail, 4)      # a silent shot plays a little slower instead of freezing
                elif need - max(0.0, avail) >= 0.15:            # a talking clip is never retimed: lips stay on the voice
                    warns.append(f"shot {s.get('n')}: clip is {need - max(0.0, avail):.2f} s short — its last frame holds")
            if offset <= -0.15:
                warns.append(f"shot {s.get('n')}: starts {-offset:.2f} s before its clip — its first frame holds")
        elif m.get("note"):
            warns.append(f"shot {s.get('n')}: {m['note']}")
        if speaking and cfg.get("punch_in") and seg["kind"] == "video":
            emph = set((emph_by_beat or {}).get(s.get("beat")) or ()) | _emph_tokens(s.get("emphasis"))
            start_z = bool(prev_speaking_end_zoomed is False)       # a jump cut between two talk shots changes framing
            seg["punch"], end_z = _punch(t0, t1, words, emph, start_z)
            prev_speaking_end_zoomed = end_z
        else:
            prev_speaking_end_zoomed = None
        segs.append(seg)
    if cfg.get("whip"):
        last_whip = -10.0
        for a, b in zip(segs, segs[1:]):
            if a["speaking"] != b["speaking"] and b["t0"] - last_whip >= 3.0 and min(a["f1"] - a["f0"], b["f1"] - b["f0"]) >= 8:
                a["whip_out"], b["whip_in"] = True, True
                last_whip = b["t0"]
    return {"total_f": total_f, "segments": segs, "warnings": warns}


def _units(segs: list) -> list:
    """Consecutive segments of one beat, as the pieces the cut-downs choose from."""
    units = []
    for s in segs:
        if units and s["beat"] is not None and units[-1]["beat"] == s["beat"]:
            units[-1]["f1"] = s["f1"]
            units[-1]["segs"].append(s["i"])
            if s["role"] and not units[-1]["role"]:
                units[-1]["role"] = s["role"]
        else:
            units.append({"beat": s["beat"], "role": s["role"], "f0": s["f0"], "f1": s["f1"], "segs": [s["i"]],
                          "product": s["product"], "type": s["type"]})
    return units


def plan_exports(segs: list, words: list, total_f: int, end_f: int = 0, cfg: dict = None) -> dict:
    """{export name: [(f0, f1) frame runs on the master clock]} — master is everything; ad_cut ≤ ad_cut_s seconds
    (hook + the best proof/value beat + product + CTA); teaser ≤ teaser_s (hook + product + CTA). Units are whole
    beats; where two kept beats are not neighbours, each side is tightened to its words (a breath before, a beat after)."""
    cfg = _cfg(cfg)
    units = _units(segs)
    full = total_f + end_f
    out = {"master": [(0, full)]}
    for u in units:
        ws = [w for w in words if u["f0"] / FPS <= (w["t0"] + w["t1"]) / 2 < u["f1"] / FPS]
        u["w0"] = ws[0]["t0"] if ws else u["f0"] / FPS
        u["w1"] = ws[-1]["t1"] if ws else u["f1"] / FPS

    def runs_of(chosen: list) -> list:
        chosen = sorted(chosen, key=lambda u: u["f0"])
        runs = []
        for u in chosen:
            if runs and runs[-1][2] is not None and runs[-1][2]["f1"] == u["f0"]:
                runs[-1][1], runs[-1][2] = u["f1"], u
            else:
                runs.append([u["f0"], u["f1"], u, u])
        res = []
        for f0, f1, last, first in [(r[0], r[1], r[2], r[3]) for r in runs]:
            a = f0 if f0 == 0 else max(f0, int(math.floor((first["w0"] - 0.10) * FPS)))
            b = f1 if f1 >= total_f else min(f1, int(math.ceil((last["w1"] + 0.22) * FPS)))
            # a cut-down piece holds whole sentences and nothing of its neighbours (Robin 10-16: "it says one word of
            # the new sentence, then it jumps"): it ends before the next word's first sound, starts after the last one
            if a > 0:
                prev_end = max((w["t1"] for w in words if w["t1"] <= first["w0"] + 0.01), default=None)
                if prev_end is not None:
                    a = max(a, min(int(math.ceil((prev_end + 0.04) * FPS)), int(math.floor((first["w0"] - 0.02) * FPS))))
            if b < total_f:
                nxt = min((w["t0"] for w in words if w["t0"] >= last["w1"] - 0.01), default=None)
                if nxt is not None:
                    b = min(b, max(int(math.floor((nxt - 0.08) * FPS)), int(math.ceil((last["w1"] + 0.03) * FPS))))
            if b - a >= 9:
                res.append((a, b))
        if end_f and res:
            if res[-1][1] == total_f:
                res[-1] = (res[-1][0], total_f + end_f)
            else:
                res.append((total_f, total_f + end_f))
        return res

    def length(chosen) -> int:
        return sum(b - a for a, b in runs_of(chosen))

    def by_role(*roles) -> list:
        return [u for u in units if u["role"] in roles]

    hooks = []
    for u in units:                                         # the opening hook beats (at least the first beat)
        if u["role"] != "hook":
            break
        hooks.append(u)
    if not hooks:
        hooks = units[:1]
    has_roles = any(u["role"] for u in units)
    ctas = by_role("cta")
    products = (by_role("product")[:1] + by_role("offer")[:1])
    proofs = by_role("proof") or by_role("value") or by_role("mechanism") or by_role("problem")
    plans = {"ad_cut": (float(cfg.get("ad_cut_s") or 30.0), [ctas, products[:1], proofs, products[1:]]),
             "teaser": (float(cfg.get("teaser_s") or 15.0), [ctas, products[:1]])}
    for name, (limit_s, groups) in plans.items():
        limit = int(math.floor(limit_s * FPS))
        chosen = list(hooks)
        if not has_roles:
            chosen = []
            for u in units:                                     # no roles: the opening beats that fit
                if length(chosen + [u]) <= limit:
                    chosen.append(u)
                else:
                    break
            if name == "teaser" and len(units) > 1 and length(chosen) <= limit:
                chosen = [units[0]] + ([units[-1]] if length([units[0], units[-1]]) <= limit else [])
        else:
            for group in groups:
                for u in group:
                    if u in chosen:
                        continue
                    if length(chosen + [u]) <= limit:
                        chosen.append(u)
                        if group is proofs:
                            break                               # one proof/value beat: the first that fits
        runs = runs_of(chosen) if chosen else []
        if not runs or sum(b - a for a, b in runs) > limit:
            runs = [(0, min(full, limit))]                      # even the hook is too long: the opening, cut short
        out[name] = runs
    return out


# ── media resolution ───────────────────────────────────────────────────────────
_IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


def _job_path(job: Path, rel) -> Path:
    if not rel:
        return None
    p = Path(str(rel))
    p = p if p.is_absolute() else job / p
    try:
        return p if p.is_file() and p.stat().st_size > 0 else None
    except OSError:
        return None


def _plain_card(dest: Path) -> Path:
    """A quiet dark gradient — the ground of a card whose clip never came (no debug text on a customer's video)."""
    if dest.is_file():
        return dest
    from PIL import Image
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    x = np.linspace(-1, 1, W, dtype=np.float32)[None, :]
    v = 0.10 + 0.07 * (1 - y) - 0.03 * x ** 2
    rgb = np.stack([v * 255 * 0.92, v * 255 * 0.96, v * 255 * 1.05], -1).clip(0, 255).astype(np.uint8)
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb, "RGB").save(dest, quality=92)
    return dest


def _resolve_media(job: Path, edit: Path, shots: list, log, packshot=None) -> dict:
    """{shot n: {"path", "kind": video|image|packshot|standin, "dur", "matrix", "note"}} — what each shot will show.
    A shot without a usable clip falls back to its keyframe, then (a product shot) to the packshot, then to a plain
    card: one missing clip never stops the video."""
    out = {}
    by_n = {s.get("n"): s for s in shots}
    for s in shots:
        n = s.get("n")
        card_txt = str(s.get("on_screen") or s.get("line") or "").strip()
        if s.get("type") == "card" and card_txt and FACES["sans"].missing(card_txt):
            # the camera department draws a card's words with the bundled Inter, which has no letters for this script
            # (Japanese, Arabic …: "no glyph" boxes): the editor draws them itself — libass finds a system font — on
            # the darkened shot before it, the ground the card picture uses
            prev = by_n.get(n - 1) if isinstance(n, int) else None
            bg = _job_path(job, (prev or {}).get("keyframe"))
            out[n] = {"path": "", "kind": "cardtext", "bg": str(bg) if bg else "", "matrix": "auto"}
            continue
        clip, key = _job_path(job, s.get("clip")), _job_path(job, s.get("keyframe"))
        info, note = None, ""
        if clip is not None and clip.suffix.lower() not in _IMAGE_EXT:
            pr = _probe(clip)
            if pr.get("video") and (pr.get("dur") or 0) > 0.05 and pr.get("w"):
                untagged = pr.get("space") in ("", "unknown", "reserved")
                info = {"path": str(clip), "kind": "video", "dur": pr["dur"], "w": pr["w"], "h": pr["h"],
                        "fps": pr.get("fps") or 0,
                        "matrix": "bt709" if untagged and min(pr["w"], pr["h"]) >= 600 else "auto"}
            else:
                note = "its clip cannot be read"
        elif clip is not None:
            info = {"path": str(clip), "kind": "image", "matrix": "auto"}
        else:
            note = "no clip" if not s.get("clip") else "its clip is missing"
        if info is None and key is not None:
            info = {"path": str(key), "kind": "image", "matrix": "auto", "note": f"{note} — showing its keyframe"}
        is_product = s.get("type") == "product" or str(s.get("product") or "none").lower() == "hero"
        if info is None and packshot is not None and is_product:
            info = {"path": str(packshot), "kind": "packshot", "matrix": "auto", "note": f"{note} — showing the packshot"}
        if info is None:
            img = _plain_card(edit / "plain_card.jpg")
            info = {"path": str(img), "kind": "standin", "matrix": "auto", "note": f"{note} — showing a plain card"}
        out[n] = info
    return out


# ── segments ───────────────────────────────────────────────────────────────────
def _cover(w: int, h: int, matrix: str) -> str:
    m = f":in_color_matrix={matrix}" if matrix and matrix != "auto" else ""
    return (f"scale={w}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos{m}"
            f":out_color_matrix=bt709:out_range=tv,format=yuv420p,crop={w}:{h}")


def _push_expr(n_frames: int, amount: float) -> str:
    """perspective corners for a slow centred push (smoothstep, sub-pixel — zoompan snaps to whole pixels and shakes)."""
    z = f"(1+{amount:.4f}*(st(0,clip(on/{max(1, n_frames - 1)},0,1))*ld(0)*(3-2*ld(0))))"
    x0, y0 = f"W*(1-1/{z})/2", f"H*(1-1/{z})/2"
    return (f"perspective=x0='{x0}':y0='{y0}':x1='W-{x0}':y1='{y0}':x2='{x0}':y2='H-{y0}':x3='W-{x0}':y3='H-{y0}'"
            f":interpolation=cubic:sense=source:eval=frame")


def _seg_graph(seg: dict) -> tuple:
    """(input args, filter graph) of one segment."""
    n = seg["f1"] - seg["f0"]
    tail = []
    if seg.get("whip_in"):
        tail.append("avgblur=sizeX=42:sizeY=1:enable='lt(n,2)'")
    if seg.get("whip_out"):
        tail.append(f"avgblur=sizeX=42:sizeY=1:enable='gte(n,{n - 2})'")
    if seg.get("fire_shift"):
        import shorts_fire
        sh = shorts_fire.shift_tail(seg)
        if sh:
            tail.append(sh)
    tail += ["setsar=1", _SETPARAMS]
    if seg["kind"] in ("endcard", "packshot", "cardtext"):
        bg = seg.get("bg")
        fg = seg.get("src")
        ins = (["-framerate", str(FPS), "-i", bg] if bg else
               ["-f", "lavfi", "-i", f"color=c=0x16181c:s={W}x{H}:r={FPS}"])
        g = (f"[0:v]{_cover(W, H, 'auto')},gblur=sigma=28,eq=brightness=-0.16:saturation=0.85,"
             f"loop=loop=-1:size=1,setpts=N/({FPS}*TB)[bg]")
        if fg:
            ins += ["-framerate", str(FPS), "-i", fg]
            lift = 190 if seg["kind"] == "endcard" else 60          # the end card leaves room for the CTA text
            push = ("," + _push_expr(seg["f1"] - seg["f0"], 0.05)) if seg["kind"] == "packshot" else ""
            g += (f";[1:v]scale=760:860:force_original_aspect_ratio=decrease:flags=lanczos,format=rgba,"
                  f"loop=loop=-1:size=1,setpts=N/({FPS}*TB)[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2-{lift}:format=auto,"
                  f"format=yuv420p{push},{','.join(tail)}[v]")
        else:
            g += f";[bg]format=yuv420p,{','.join(tail)}[v]"
        return ins, g
    if seg["kind"] in ("image", "standin"):
        ins = ["-framerate", str(FPS), "-i", seg["src"]]
        push = 0.0 if seg["type"] == "card" else (0.06 if seg["type"] == "product" else 0.045)
        chain = [_cover(W, H, seg.get("matrix", "auto")), f"loop=loop=-1:size=1", f"setpts=N/({FPS}*TB)"]
        if push:
            chain.append(_push_expr(n, push))
        return ins, "[0:v]" + ",".join(chain + tail) + "[v]"
    # a clip: seek to where this segment starts in it; frames before its start / after its end hold
    off = float(seg["offset"])
    dur = float(seg.get("dur") or 0)
    ss = max(0.0, off)
    if dur and ss > dur - 1.5 / FPS:
        ss = max(0.0, dur - 3.0 / FPS)
    ins = (["-ss", f"{ss:.4f}"] if ss > 0 else []) + ["-i", seg["src"]]
    pre = ["setpts=PTS-STARTPTS"]
    if seg.get("retime", 1.0) > 1.0005:
        pre.append(f"setpts=PTS*{seg['retime']:.5f}")
    pre.append(f"fps={FPS}")
    lead = max(0.0, -off)
    pre.append(f"tpad=start_duration={lead:.4f}:start_mode=clone:stop=-1:stop_mode=clone" if lead > 0.5 / FPS
               else "tpad=stop=-1:stop_mode=clone")
    mtx = seg.get("matrix", "auto")
    if seg.get("punch"):
        en = "+".join(f"between(t,{a:.4f},{max(a, b - 0.5 / FPS):.4f})" for a, b in seg["punch"])
        zw, zh = int(round(W * 1.10 / 2) * 2), int(round(H * 1.10 / 2) * 2)
        # the crop is taken from the scaled frame's own size (iw/ih): a clip that is not 9:16 scales wider or taller
        # than zw x zh, and fixed offsets would punch into its edge instead of its centre. Horizontally centred,
        # vertically 42 % down the spare height — toward the face, a little above centre.
        g = (f"[0:v]{','.join(pre)},split=2[a][b];[a]{_cover(W, H, mtx)}[a1];"
             f"[b]{_cover(zw, zh, mtx).rsplit(',crop', 1)[0]},crop={W}:{H}:(iw-{W})/2:(ih-{H})*0.42[b1];"
             f"[a1][b1]overlay=0:0:enable='{en}',format=yuv420p,{','.join(tail)}[v]")
        return ins, g
    return ins, f"[0:v]{','.join(pre)},{_cover(W, H, mtx)},{','.join(tail)}[v]"


def _seg_sig(seg: dict) -> str:
    """What a segment's pixels depend on: its source file, where it is cut, and how it is framed."""
    key = {k: seg.get(k) for k in ("kind", "offset", "retime", "punch", "whip_in", "whip_out", "type", "matrix", "f0", "f1")}
    if seg.get("fire_shift"):
        key.update(fire_shift=seg["fire_shift"], fire_anim=bool(seg.get("fire_anim")))
    key.update(src=_stat(seg["src"]) if seg.get("src") else "", bg=_stat(seg["bg"]) if seg.get("bg") else "", v=VERSION)
    return _sig(key)


def _render_segment(seg: dict, edit: Path, log) -> Path:
    n = seg["f1"] - seg["f0"]
    out = edit / f"seg_{seg['i']:02d}.mp4"
    sig = _seg_sig(seg)
    if _fresh(edit, out, sig) and _readable(out):
        return out
    _unstamp(edit, out)
    ins, graph = _seg_graph(seg)
    args = ins + ["-filter_complex", graph, "-map", "[v]"] + _enc_inter(n)
    _ffmpeg(args, out, timeout=90 + 12 * n / FPS, what=f"shot {seg.get('n')} ({seg['kind']})", log=log,
            verify=_expect_frames(n))
    _stamp(edit, out, sig)
    return out


# ── captions (ASS) ─────────────────────────────────────────────────────────────
def _ass_hex(hex_: str, alpha: str = "00") -> str:
    """"#RRGGBB" → "&HAABBGGRR" (ASS colour order) — the same rule as make_video._ass_hex."""
    h = str(hex_ or "#FFFFFF").lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        h = "FFFFFF"
    return f"&H{alpha}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _ass_time(t: float, up: bool = False) -> str:
    cs = int(math.ceil(max(0.0, t) * 100 - 1e-6)) if up else int(math.floor(max(0.0, t) * 100 + 1e-6))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _esc(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).replace("\\", "/").replace("{", "(").replace("}", ")").strip()


# what each caption style is made of; sizes are capital heights in pixels on the 1920-tall frame
STYLES = {
    "editorial": {"face": "sans", "cap": 46, "emph": "serif_i", "emph_cap": 66, "words": 4, "y": 0.62, "single": 520,
                  "spacing": -1.5, "reveal": "word", "glow": True, "upper": False, "box": False},
    "punch": {"face": "heavy", "cap": 70, "emph": None, "words": 3, "y": 0.57, "single": 700, "spacing": 1.0,
              "reveal": "chunk", "glow": False, "upper": True, "box": True},
    "clean": {"face": "semi", "cap": 40, "emph": None, "words": 6, "y": 0.70, "single": 760, "spacing": 0.0,
              "reveal": "fade", "glow": True, "upper": False, "box": False},
}
CARD = {  # the hook card / beat cards / end card text, by caption style
    "editorial": {"face": "sans", "cap": 62, "emph": "serif_i", "emph_cap": 86, "box": False, "upper": False},
    "punch": {"face": "heavy", "cap": 84, "emph": None, "emph_cap": 0, "box": True, "upper": True},
    "clean": {"face": "sans", "cap": 56, "emph": None, "emph_cap": 0, "box": True, "upper": False},
}
CARD["none"] = CARD["clean"]
HOOK_Y, ENDCARD_Y = 740, 1330


class _Piece:
    """One word laid out: its text, face, ASS size, width."""
    __slots__ = ("text", "face", "size", "width", "emph", "accent", "glue")

    def __init__(self, text, face, size, spacing, emph=False, accent=False, glue=False):
        self.text, self.face, self.size, self.emph, self.accent, self.glue = text, face, size, emph, accent, glue
        self.width = face.width(text, size, spacing)


def _lay(pieces: list, space_w: float, single: float, max_w: float = MAX_LINE_W, max_lines: int = 2) -> tuple:
    """(lines as lists of piece indexes, widest line px): one line when short, else the most even split."""
    n = len(pieces)
    widths = [p.width for p in pieces]

    def lw(a, b):                                       # a glued piece (a script without spaces) has no space before it
        return sum(widths[a:b]) + space_w * sum(1 for j in range(a + 1, b) if not pieces[j].glue)
    total = lw(0, n)
    if n <= 1 or total <= min(single, max_w) or max_lines == 1:
        return [list(range(n))], total
    best = None
    for k in range(1, n):
        m = max(lw(0, k), lw(k, n))
        # a slightly longer bottom line reads better (the pyramid of the reference captions)
        score = m + (0.0 if lw(k, n) >= lw(0, k) else 8.0)
        if best is None or score < best[0]:
            best = (score, k, m)
    return [list(range(best[1])), list(range(best[1], n))], best[2]


def _block_h(pieces: list, lines: list) -> float:
    return sum(max(pieces[j].face.line_h(pieces[j].size) for j in ln) for ln in lines)


def _chunks(words: list, cuts: list, st: dict, scale_fn) -> list:
    """Caption cards: up to st['words'] words, never across a sentence end, a cut or a pause, and never wider than two
    lines of the safe zone; a lone last word joins the card before it when it fits."""
    cards, cur = [], []

    def fits(ws) -> bool:
        pieces = scale_fn(ws)
        if not pieces:
            return True
        lines, widest = _lay(pieces, pieces[0].face.width(" ", pieces[0].size), st["single"])
        return widest <= MAX_LINE_W and len(lines) <= 2

    def cut_between(a, b) -> bool:
        return any(a < c <= b for c in cuts)

    for w in words:
        if cur:
            prev = cur[-1]
            brk = (len(cur) >= st["words"] or _ends_sentence(prev["w"]) or (_ends_clause(prev["w"]) and len(cur) >= 2)
                   or (w.get("glue") and sum(len(x["w"]) for x in cur) + len(w["w"]) > WIDE_CARD)
                   or cut_between((prev["t0"] + prev["t1"]) / 2, (w["t0"] + w["t1"]) / 2)
                   or w["t0"] - prev["t1"] > 0.6 or not fits(cur + [w]))
            if brk:
                cards.append(cur)
                cur = []
        cur.append(w)
    if cur:
        cards.append(cur)
    merged = []
    for c in cards:
        if (merged and len(c) == 1 and not _ends_sentence(merged[-1][-1]["w"]) and len(merged[-1]) < st["words"]
                and not cut_between(merged[-1][-1]["t0"], c[0]["t1"]) and c[0]["t0"] - merged[-1][-1]["t1"] <= 0.35
                and fits(merged[-1] + c)):
            merged[-1] = merged[-1] + c
        else:
            merged.append(c)
    return merged


def build_captions(words: list, segs: list, total_f: int, script: dict, cfg: dict, emph_by_beat: dict = None,
                   end_f: int = 0) -> tuple:
    """(ASS document, layout boxes, stats) for the whole master — captions, hook card, beat cards, AI label, end card text.
    Boxes are estimated (x0, y0, x1, y1) per text block, for the safe-zone check."""
    cfg = _cfg(cfg)
    script = script or {}
    style = cfg["caption_style"]
    total = (total_f + end_f) / FPS
    voice_end = total_f / FPS
    cuts = [s["t0"] for s in segs[1:]]
    seg_at = lambda t: next((s for s in segs if s["t0"] <= t < s["t1"]), segs[-1] if segs else None)
    emph_by_beat = emph_by_beat or {}
    all_emph = set().union(*emph_by_beat.values()) if emph_by_beat else set()
    events, boxes = [], []
    stats = {"style": style, "cards": 0, "emphasis": 0, "hook": False, "beat_cards": 0, "label": "", "end_card": False}
    accent = _ass_hex(str(cfg.get("caption_accent") or "#26F3ED"))

    def is_emph(w) -> bool:
        seg = seg_at((w["t0"] + w["t1"]) / 2)
        toks = emph_by_beat.get(seg["beat"]) if seg else None
        return sc.norm_word(w["w"]) in (toks or ())

    # ── word captions ──
    if style in STYLES and words:
        st = STYLES[style]
        base = FACES[st["face"]]
        size = base.ass_size(st["cap"])
        efc = FACES[st["emph"]] if st.get("emph") else None
        esize = efc.ass_size(st["emph_cap"]) if efc else 0
        fallback_emph = not all_emph and style == "editorial"
        # letter spacing turns libass' shaping off (Arabic unjoined and reversed, Devanagari unshaped): none for a
        # script the face lacks
        sp = 0.0 if base.missing(" ".join(w["w"] for w in words)) else st["spacing"]

        def pieces_for(ws, scale=1.0, keyword=-1):
            out = []
            for k, w in enumerate(ws):
                txt = _esc(w["w"])
                txt = txt.upper() if st["upper"] else txt
                em = bool(efc) and (w.get("_emph") if "_emph" in w else is_emph(w))
                if em:
                    out.append(_Piece(txt, efc, esize * scale, 0.0, emph=True, glue=bool(w.get("glue"))))
                else:
                    out.append(_Piece(txt, base, size * scale, sp, accent=(k == keyword),
                                      glue=bool(w.get("glue"))))
            return out

        cards = _chunks(_caption_words(words), cuts, st, lambda ws: pieces_for(ws))
        for ci, ws in enumerate(cards):
            ws = [dict(w) for w in ws]
            if efc:
                flags = [is_emph(w) for w in ws]
                if fallback_emph and not any(flags) and ci % 2 == 0:
                    # no emphasis words in the script: the longest word of every other card, like the template
                    lens = [len(sc.norm_word(w["w"])) for w in ws]
                    if lens and max(lens) >= 7:
                        flags[lens.index(max(lens))] = True
                seen = 0
                for w, fl in zip(ws, flags):
                    w["_emph"] = bool(fl) and seen < 2
                    seen += 1 if fl else 0
                stats["emphasis"] += sum(1 for w in ws if w["_emph"])
            keyword = -1
            if style == "punch":
                ek = [k for k, w in enumerate(ws) if is_emph(w)]
                if ek:
                    keyword = ek[0]
                else:
                    lens = [len(sc.norm_word(w["w"])) for w in ws]
                    if lens and max(lens) >= 6:
                        keyword = len(lens) - 1 - lens[::-1].index(max(lens))
            scale = 1.0
            pieces = pieces_for(ws, scale, keyword)
            space = pieces[0].face.width(" ", pieces[0].size)
            lines, widest = _lay(pieces, space, st["single"])
            if widest > MAX_LINE_W:                               # one very long word: shrink this card to fit
                scale = max(0.6, MAX_LINE_W / widest)
                pieces = pieces_for(ws, scale, keyword)
                space = pieces[0].face.width(" ", pieces[0].size)
                lines, widest = _lay(pieces, space, st["single"])
            y = int(round(H * st["y"]))
            bh = _block_h(pieces, lines)
            y = int(min(max(y, SAFE[1] + bh / 2 + 4), SAFE[3] - bh / 2 - 4))
            # timing: from the first word's onset to the next card, never past a cut, at most 0.4 s after the last word
            t0 = max(0.0, ws[0]["t0"] - 0.04)
            prev_cut = max([c for c in cuts if c <= ws[0]["t0"] + 0.02] or [0.0])
            t0 = max(t0, prev_cut)
            nxt = cards[ci + 1][0]["t0"] - 0.04 if ci + 1 < len(cards) else voice_end
            next_cut = min([c for c in cuts if c > ws[-1]["t0"]] or [voice_end])
            t1 = min(nxt, next_cut, ws[-1]["t1"] + 0.4, voice_end)
            t1 = max(t1, min(t0 + 0.25, nxt, next_cut, voice_end))     # at least 0.25 s, never over the next card
            if t1 <= t0 + 0.02:
                continue
            under = seg_at((ws[0]["t0"] + ws[-1]["t1"]) / 2)
            if under is not None and under.get("type") == "card":
                # a text card shows its own words big in the middle of the frame: captions on top of it were a second,
                # overlapping block of text (cards never cross a cut, so the whole caption card sits on this shot)
                stats["over_card"] = stats.get("over_card", 0) + 1
                continue
            boxes.append(("caption", 540 - widest / 2, y - bh / 2, 540 + widest / 2, y + bh / 2))
            stats["cards"] += 1
            stats.setdefault("card_words", []).append(len(ws))
            if st["box"]:
                pad_x, pad_y = 22, 10
                events.append(_box_event(0, t0, t1, 540, y, widest + 2 * pad_x, bh + 2 * pad_y, pop=True))
            if st["reveal"] == "word":
                onsets = [t0] + [min(t1, max(t0, w["t0"] - 0.03)) for w in ws[1:]]   # the card opens on its first word
                for k in range(len(ws)):
                    a = onsets[k]
                    b = onsets[k + 1] if k + 1 < len(ws) else t1
                    if b - a < 0.02:
                        continue
                    for layer in (("glow", "text") if st["glow"] else ("text",)):
                        events.append(_text_event(1 if layer == "text" else 0, a, b, 540, y, pieces, lines, base, size,
                                                  sp, layer, shown=k, new=k, accent=accent))
            else:
                fx = "\\fad(80,80)" if st["reveal"] == "fade" else "\\fscx88\\fscy88\\t(0,90,\\fscx100\\fscy100)"
                for layer in (("glow", "text") if st["glow"] else ("text",)):
                    events.append(_text_event(1 if layer == "text" else 0, t0, t1, 540, y, pieces, lines, base, size,
                                              sp, layer, shown=len(ws), new=-1, accent=accent, fx=fx,
                                              outline=(style == "punch")))

    # ── hook card, beat cards ──
    card = CARD.get(style, CARD["clean"])
    hook = script.get("hook")
    hook = hook if isinstance(hook, dict) else {"on_screen": hook if isinstance(hook, str) else ""}
    hook_text = str(hook.get("on_screen") or "").strip()
    hook_end = 0.0
    # a hook that is itself a text card already shows its words: a hook card on top of it doubled them
    if cfg.get("hook_card") and hook_text and segs and segs[0].get("type") != "card":
        units = _units(segs)
        first = units[0]
        hook_seg_end = first["f1"] / FPS
        hook_end = min(2.5, max(1.2, hook_seg_end), voice_end)
        hook_emph = emph_by_beat.get(first["beat"]) or set()
        b = _card_events(events, hook_text, 0.0, hook_end, HOOK_Y, card, hook_emph, accent, big=1.0, pop_in=True)
        if b:
            boxes.append(("hook",) + b)
            stats["hook"] = True
    for s in segs:
        txt = str(s.get("on_screen") or "").strip()
        if txt and s["type"] == "card" and s.get("kind") in ("standin", "cardtext"):
            # a text card whose picture never came (or whose words the editor draws, see _resolve_media): its words
            # on the card's ground, for as long as the shot runs — whatever beat_cards says, a card is its words
            bx = _card_events(events, txt, s["t0"], s["t1"], int(H * 0.45), card, emph_by_beat.get(s["beat"]) or set(),
                              accent, big=0.9, pop_in=True, fade_in=True)
            if bx:
                boxes.append(("card",) + bx)
                stats["beat_cards"] += 1
    if cfg.get("beat_cards"):
        seen_beats = set()
        for s in segs:
            txt = str(s.get("on_screen") or "").strip()
            # one layer of text at a time, like the references: mid-video the spoken words carry it; a card over
            # them only for the call to action (the hook has its own card above)
            if not txt or s["beat"] in seen_beats or s["type"] == "card" or s["role"] not in BEAT_CARD_ROLES:
                continue
            seen_beats.add(s["beat"])
            a = s["t0"]
            if a < hook_end + 0.2:
                continue
            u_end = max(x["t1"] for x in segs if x["beat"] == s["beat"]) if s["beat"] is not None else s["t1"]
            b_ = min(a + 2.0, u_end - 0.05)
            if b_ - a < 0.6:
                continue
            bx = _card_events(events, txt, a, b_, HOOK_Y, card, emph_by_beat.get(s["beat"]) or set(), accent,
                              big=0.74, pop_in=True, fade_in=True)
            if bx:
                boxes.append(("beat",) + bx)
                stats["beat_cards"] += 1

    # ── end card text ──
    if end_f:
        cta = script.get("cta") if isinstance(script.get("cta"), dict) else {}
        c = cfg.get("cta") if isinstance(cfg.get("cta"), dict) else {}
        txt = str(cta.get("on_screen") or c.get("text") or "").strip()
        if txt:
            bx = _card_events(events, txt, voice_end, total, ENDCARD_Y, card, set(), accent, big=0.9, pop_in=True)
            if bx:
                boxes.append(("end",) + bx)
                stats["end_card"] = True

    # ── the AI label, the whole video long ──
    if cfg.get("ai_label", False):
        label = ai_label(script.get("language") or cfg.get("language"))
        face = FACES["semi"]
        size = face.ass_size(21)
        x, y = SAFE[0] + 6, SAFE[1] + 6
        w_ = face.width(label, size)
        common = f"\\an7\\pos({x},{y})\\fn{face.family}\\fs{size:.1f}\\b{1 if face.bold else 0}\\i0"
        events.append(f"Dialogue: 2,{_ass_time(0)},{_ass_time(total, up=True)},Glow,,0,0,0,,"
                      f"{{{common}\\bord3\\blur3\\3a&H90&}}{_esc(label)}")
        events.append(f"Dialogue: 3,{_ass_time(0)},{_ass_time(total, up=True)},Text,,0,0,0,,"
                      f"{{{common}\\1a&H10&}}{_esc(label)}")
        boxes.append(("label", x, y, x + w_, y + face.line_h(size)))
        stats["label"] = label
    doc_text = " ".join([w["w"] for w in words] + [hook_text, stats["label"]]
                        + [str(s.get("on_screen") or "") for s in segs]
                        + [str((script.get("cta") or {}).get("on_screen") or "") if isinstance(script.get("cta"), dict)
                           else ""])
    family = _system_face(script.get("language") or cfg.get("language"), doc_text)
    stats["system_face"] = family
    return _ass_doc(events, family), boxes, stats


def _box_event(layer, t0, t1, x, y, w, h, pop=False, r=12, fx="") -> str:
    w, h = int(round(w)), int(round(h))
    r = min(r, h // 2, w // 2)
    shape = (f"m {r} 0 l {w - r} 0 b {w} 0 {w} 0 {w} {r} l {w} {h - r} b {w} {h} {w} {h} {w - r} {h} "
             f"l {r} {h} b 0 {h} 0 {h} 0 {h - r} l 0 {r} b 0 0 0 0 {r} 0")
    p = "\\fscx88\\fscy88\\t(0,90,\\fscx100\\fscy100)" if pop else ""
    return (f"Dialogue: {layer},{_ass_time(t0, up=True)},{_ass_time(t1)},Box,,0,0,0,,"
            f"{{\\an5\\pos({int(x)},{int(y)}){p}{fx}\\p1}}{shape}{{\\p0}}")


def _text_event(layer, t0, t1, x, y, pieces, lines, base, size, spacing, kind, shown, new, accent, fx="",
                outline=False) -> str:
    """One state of a caption card: words up to `shown` visible (the word `new` fading in), the rest transparent so the
    layout never moves. kind "glow" draws only a soft dark halo under the same glyphs."""
    reset = f"\\b{1 if base.bold else 0}\\i{1 if base.italic else 0}\\fn{base.family}\\fs{size:.1f}\\fsp{spacing:g}"
    rows = []
    for ln in lines:
        parts = []
        for j in ln:
            p = pieces[j]
            tags = ""
            if p.face is not base or abs(p.size - size) > 0.05:
                tags += (f"\\b{1 if p.face.bold else 0}\\i{1 if p.face.italic else 0}"
                         f"\\fn{p.face.family}\\fs{p.size:.1f}\\fsp0")
            if kind == "glow":
                if j > shown and shown >= 0 and new >= 0:
                    tags += "\\3a&HFF&"
                elif j == new:
                    tags += "\\3a&HFF&\\t(0,140,\\3a&H6A&)"
                else:
                    tags += "\\3a&H6A&"
            else:
                if new >= 0 and j > shown:
                    tags += "\\alpha&HFF&"
                elif j == new:
                    tags += "\\alpha&HB4&\\t(0,140,\\alpha&H00&)"
                else:
                    tags += "\\alpha&H00&"
                if p.accent:
                    tags += f"\\1c{accent}"
            after = reset if (p.face is not base or abs(p.size - size) > 0.05) else ""
            if p.accent and kind != "glow":
                after += "\\1c&HFFFFFF&"
            sep = "" if not parts or p.glue else " "
            parts.append(sep + f"{{{tags}}}{p.text}" + (f"{{{after}}}" if after else ""))
        rows.append("".join(parts))
    head = f"\\an5\\pos({int(x)},{int(y)}){reset}{fx}"
    if kind == "glow":
        head += "\\1a&HFF&\\bord6\\blur7\\shad0\\3c&H000000&"
    elif outline:
        head += "\\bord2.5\\3c&H101010&\\shad0"
    else:
        head += "\\bord0\\shad0"
    style = "Glow" if kind == "glow" else "Text"
    return (f"Dialogue: {layer},{_ass_time(t0, up=True)},{_ass_time(t1)},{style},,0,0,0,,"
            f"{{{head}}}" + "\\N".join(rows))


def _card_events(events: list, text: str, t0: float, t1: float, y: int, card: dict, emph: set, accent: str,
                 big: float = 1.0, pop_in: bool = True, fade_in: bool = False):
    """Hook / beat / end card text (one block, ≤2 lines, fitted to the safe zone); appends its events, returns its box."""
    if t1 - t0 < 0.2:
        return None
    base = FACES[card["face"]]
    efc = FACES[card["emph"]] if card.get("emph") else None
    words, glue = [], []
    for tok in str(text).split():
        for piece, glued in _wide_pieces(tok):
            words.append(piece)
            glue.append(glued)
    if not words:
        return None
    # letter spacing turns libass' shaping off — Arabic came out unjoined and reversed: none for letters a face lacks
    sp = 0.0 if base.missing(text) else (-1.0 if base is FACES["sans"] else 0.0)
    scale = big
    for _ in range(12):
        size = base.ass_size(card["cap"] * scale)
        esize = efc.ass_size(card["emph_cap"] * scale) if efc else 0
        pieces = []
        kw = -1
        if not efc:
            ek = [k for k, w in enumerate(words) if sc.norm_word(w) in emph]
            kw = ek[0] if ek else -1
        for k, w in enumerate(words):
            txt = _esc(w).upper() if card["upper"] else _esc(w)
            if efc and sc.norm_word(w) in emph:
                pieces.append(_Piece(txt, efc, esize, 0.0, emph=True, glue=glue[k]))
            else:
                pieces.append(_Piece(txt, base, size, sp, accent=(k == kw), glue=glue[k]))
        space = base.width(" ", size)
        lines, widest = _lay(pieces, space, 9999, max_w=MAX_LINE_W - (40 if card["box"] else 0))
        bh = _block_h(pieces, lines) + (24 if card["box"] else 0)
        if widest <= MAX_LINE_W - (40 if card["box"] else 0) and len(lines) <= 2 and bh <= (SAFE[3] - SAFE[1]) / 3:
            break
        scale *= 0.9
    y = int(min(max(y, SAFE[1] + bh / 2 + 6), SAFE[3] - bh / 2 - 6))
    fx = ("\\fscx94\\fscy94\\t(0,160,\\fscx100\\fscy100)" if pop_in else "") + \
         ("\\fad(120,150)" if fade_in else "\\fad(0,150)")
    if card["box"]:
        events.append(_box_event(0, t0, t1, 540, y, widest + 44, bh, pop=False, fx=fx))
    else:
        events.append(_text_event(0, t0, t1, 540, y, pieces, lines, base, size, sp, "glow", shown=len(words), new=-1,
                                  accent=accent, fx=fx))
    events.append(_text_event(1, t0, t1, 540, y, pieces, lines, base, size, sp,
                              "text", shown=len(words), new=-1, accent=accent, fx=fx, outline=card["upper"]))
    return (540 - widest / 2 - (22 if card["box"] else 0), y - bh / 2, 540 + widest / 2 + (22 if card["box"] else 0),
            y + bh / 2)


# system faces named to libass for Chinese / Japanese / Korean: no bundled face has those letters, and libass' own
# fallback search misses CJK ideographs on some systems (every Chinese letter came out as a "no glyph" box on a Mac
# whose fontconfig lists three Chinese fonts). (family, files that show it is installed) — the first one present wins.
def _win_fonts(*names) -> tuple:
    root = Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows") / "Fonts"
    return tuple(str(root / n) for n in names)


_SYSTEM_FACES = {
    "zh": [("Hiragino Sans GB", ("/System/Library/Fonts/Hiragino Sans GB.ttc",)),
           ("Heiti SC", ("/System/Library/Fonts/STHeiti Medium.ttc", "/System/Library/Fonts/STHeiti Light.ttc")),
           ("Microsoft YaHei", _win_fonts("msyh.ttc", "msyh.ttf", "msyhbd.ttc")),
           ("Noto Sans CJK SC", ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                                 "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"))],
    "ja": [("Hiragino Sans", ("/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc", "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc")),
           ("Hiragino Sans GB", ("/System/Library/Fonts/Hiragino Sans GB.ttc",)),
           ("Yu Gothic", _win_fonts("YuGothB.ttc", "YuGothM.ttc", "yugothib.ttf")),
           ("Meiryo", _win_fonts("meiryo.ttc")),
           ("Noto Sans CJK JP", ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                                 "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"))],
    "ko": [("Apple SD Gothic Neo", ("/System/Library/Fonts/AppleSDGothicNeo.ttc",)),
           ("Malgun Gothic", _win_fonts("malgun.ttf", "malgunbd.ttf")),
           ("Noto Sans CJK KR", ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                                 "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"))],
}


def _system_face(language, text: str) -> str:
    """The system family the captions are drawn in when the text is Chinese, Japanese or Korean; "" otherwise (or
    when none of the known faces is installed — libass then tries its own fallback)."""
    has = lambda lo, hi: any(lo <= ord(ch) <= hi for ch in text or "")
    kana, hangul = has(0x3040, 0x30FF), has(0xAC00, 0xD7AF) or has(0x1100, 0x11FF)
    if not (kana or hangul or has(0x4E00, 0x9FFF) or has(0x3400, 0x4DBF)):
        return ""
    code = lang_code(language)
    if code not in _SYSTEM_FACES:
        code = "ja" if kana else ("ko" if hangul else "zh")
    for family, files in _SYSTEM_FACES[code]:
        if any(Path(f).is_file() for f in files):
            return family
    return ""


def _ass_doc(events: list, family: str = "") -> str:
    """The ASS file. `family` (a system face for Chinese / Japanese / Korean) replaces every bundled face by name."""
    base = FACES["sans"]
    fam = family or base.family
    if family:
        events = [re.sub(r"\\fn[^\\}]*", lambda m: "\\fn" + family, e) for e in events]
    fmt = ("Style: {n},{f},{s},{p},&H000000FF,{o},{b},{bold},0,0,0,100,100,0,0,1,{ol},0,5,0,0,0,1")
    styles = [fmt.format(n="Text", f=fam, s=76, p="&H00FFFFFF", o="&H00101010", b="&H00000000", bold=-1, ol=0),
              fmt.format(n="Glow", f=fam, s=76, p="&HFF000000", o="&H6A000000", b="&HFF000000", bold=-1, ol=6),
              fmt.format(n="Box", f=fam, s=76, p="&H5A000000", o="&HFF000000", b="&HFF000000", bold=0, ol=0)]
    head = ("[Script Info]\nScriptType: v4.00+\nTitle: Frontier short\n"
            f"PlayResX: {W}\nPlayResY: {H}\nWrapStyle: 2\nScaledBorderAndShadow: yes\nYCbCr Matrix: TV.709\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
            "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding\n" + "\n".join(styles) +
            "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    return head + "\n".join(events) + "\n"


# ── sound ──────────────────────────────────────────────────────────────────────
def _decode(path: Path, channels: int, timeout: float = 180) -> np.ndarray:
    r = _run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-vn", "-f", "f32le", "-ac", str(channels),
              "-ar", str(SR), "-"], timeout, binary=True)
    if r.returncode != 0 or not r.stdout:
        msg = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or ["no audio"]
        raise EditError(f"cannot read the sound of {Path(path).name}: {msg[0][-200:]}")
    x = np.frombuffer(r.stdout[: len(r.stdout) // (4 * channels) * 4 * channels], np.float32)
    return x.reshape(-1, channels).copy()


def _write_wav(path: Path, x: np.ndarray) -> Path:
    """A 32-bit float WAV (no clipping before the mastering pass), written atomically."""
    x = np.ascontiguousarray(x, dtype="<f4")
    ch = 1 if x.ndim == 1 else x.shape[1]
    data = x.tobytes()
    hdr = (b"RIFF" + struct.pack("<I", 4 + 26 + 12 + 8 + len(data)) + b"WAVE"
           + b"fmt " + struct.pack("<IHHIIHHH", 18, 3, ch, SR, SR * ch * 4, ch * 4, 32, 0)
           + b"fact" + struct.pack("<II", 4, len(x)) + b"data" + struct.pack("<I", len(data)))
    path = Path(path)
    tmp = path.with_name(f".{path.stem}.part{path.suffix}")
    with open(tmp, "wb") as fh:
        fh.write(hdr)
        fh.write(data)
    tmp.replace(path)
    return path


def _loudness(path: Path, timeout: float = 180) -> dict:
    """{"I": LUFS integrated, "TP": dBTP} of a file (EBU R128, ffmpeg's loudnorm analysis)."""
    r = _run(["ffmpeg", "-hide_banner", "-nostats", "-nostdin", "-i", str(path), "-vn", "-af",
              "loudnorm=I=-14:TP=-1:LRA=20:print_format=json", "-f", "null", "-"], timeout)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr or "")
    if not m:
        raise EditError(f"cannot measure the loudness of {Path(path).name}")
    d = json.loads(m.group(0))

    def num(k, dflt):
        try:
            v = float(d.get(k))
            return v if math.isfinite(v) else dflt
        except (TypeError, ValueError):
            return dflt
    return {"I": num("input_i", -70.0), "TP": num("input_tp", -70.0), "LRA": num("input_lra", 0.0)}


def _master_audio(src: Path, out: Path, cfg: dict, log, what: str) -> dict:
    """Two-pass loudness: measure, then one linear gain to the target with a true-peak ceiling (a lookahead limiter
    that only touches the rare peak above it), then measure again — and correct once more if the limiter cost loudness."""
    target, tp = float(cfg.get("lufs") or -14.0), float(cfg.get("true_peak") or -1.0)
    m = _loudness(src)
    if m["I"] <= -60:
        shutil.copyfile(src, out)
        log(f"edit: {what} — the sound is silent, left as it is")
        return {"I": m["I"], "TP": m["TP"]}
    # the limiter runs at 4x the sample rate, so it also catches the peaks between samples (true peak); its ceiling
    # sits a little under the target because the AAC encode adds a few tenths of a dB
    cur, ceiling = src, tp - 0.7
    for attempt in range(4):
        gain = target - m["I"]
        lim = min(1.0, max(0.0625, 10 ** (ceiling / 20)))
        af = (f"volume={gain:.3f}dB,aresample={SR * 4},alimiter=limit={lim:.5f}:attack=3:release=60:level=false"
              f":latency=true,aresample={SR}")
        tmp = out.with_name(out.stem + f".pass{attempt}.wav")
        _ffmpeg(["-i", str(cur), "-af", af, "-ar", str(SR), "-ac", "2", "-c:a", "pcm_f32le"], tmp, timeout=240,
                what=f"{what} loudness", log=log)
        got = _loudness(tmp)
        if cur != src:
            try:
                Path(cur).unlink()
            except OSError:
                pass
        cur = tmp
        if got["TP"] > tp - 0.2:
            ceiling -= 0.5
        if abs(got["I"] - target) <= 0.3 and got["TP"] <= tp - 0.2:
            m = got
            break
        m = {"I": got["I"], "TP": got["TP"]}
    Path(cur).replace(out)
    return {"I": round(m["I"], 2), "TP": round(m["TP"], 2)}


def _speech_env(words: list, n: int) -> np.ndarray:
    """0..1 per audio sample: 1 while a word is spoken (with a breath of lead and tail), smoothed so the music dips and
    returns over ~150 ms instead of switching."""
    rate = 100
    m = np.zeros(int(math.ceil(n / SR * rate)) + 2, np.float32)
    spans = sorted((max(0.0, w["t0"] - 0.06), w["t1"] + 0.2) for w in words)
    merged = []
    for a, b in spans:
        if merged and a - merged[-1][1] < 0.3:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    for a, b in merged:
        m[int(a * rate): int(math.ceil(b * rate)) + 1] = 1.0
    k = 15
    if len(m) > k:
        m = np.convolve(m, np.hanning(k) / np.hanning(k).sum(), mode="same").astype(np.float32)
    t = np.arange(n, dtype=np.float64) / SR * rate
    return np.interp(t, np.arange(len(m)), m).astype(np.float32)


def _fade(x: np.ndarray, n_in: int, n_out: int) -> np.ndarray:
    if n_in > 0 and len(x):
        k = min(n_in, len(x))
        x[:k] *= np.linspace(0, 1, k, dtype=np.float32)[:, None] if x.ndim == 2 else np.linspace(0, 1, k, dtype=np.float32)
    if n_out > 0 and len(x):
        k = min(n_out, len(x))
        x[-k:] *= np.linspace(1, 0, k, dtype=np.float32)[:, None] if x.ndim == 2 else np.linspace(1, 0, k, dtype=np.float32)
    return x


_SFX_CACHE = {}


def _sfx_sound(name: str):
    """(stereo float32 at peak 1.0, key second) — a recording from assets/sfx/shorts/<name>.* when one is there (your
    own licence), else sfx.py's synthesised sound (nothing to license). None when neither works."""
    if name in _SFX_CACHE:
        return _SFX_CACHE[name]
    got = None
    for ext in (".wav", ".mp3", ".m4a", ".flac", ".ogg"):
        f = SFX_DIR / "shorts" / f"{name}{ext}"
        if f.is_file():
            try:
                x = _decode(f, 2)[: SR * 6]
                if len(x) > SR // 50:
                    x /= (np.abs(x).max() + 1e-9)
                    key = len(x) / SR if name == "riser" else (0.0 if name in ("pop",) else float(np.argmax(np.abs(x).max(1))) / SR)
                    got = (x.astype(np.float32), key)
            except EditError:
                got = None
            break
    if got is None:
        try:
            import sfx
            fn = {"whip": lambda: sfx.whip(), "whoosh": lambda: sfx.whoosh(dur=0.8, seed=11),
                  "pop": lambda: sfx.pop(), "riser": lambda: sfx.riser(dur=1.6, seed=13)}.get(name)
            if fn:
                x, key = fn()
                x = np.asarray(x, np.float32)
                x /= (np.abs(x).max() + 1e-9)
                got = (x, float(key))
        except Exception:                                   # noqa: BLE001 - a missing effect never stops the edit
            got = None
    _SFX_CACHE[name] = got
    return got


def plan_sfx(segs: list, cfg: dict, end_f: int = 0, total_f: int = 0) -> list:
    """[(second the sound lands on, name, gain dB)] on the master clock: a whip/whoosh on a cut between a talking shot
    and an action shot, a pop when the product is first shown, a soft riser into the CTA — a beat's own `sfx` wins
    over these ("none" silences its cut), and two sounds never sit closer than 0.6 s."""
    cfg = _cfg(cfg)
    if not cfg.get("sfx", True):
        return []
    db = float(cfg.get("sfx_db") or -18.0)
    ev = []
    seen_product, seen_beats = False, set()
    for k, s in enumerate(segs):
        first_of_beat = s["beat"] is None or s["beat"] not in seen_beats
        seen_beats.add(s["beat"])
        own = s["sfx"] if first_of_beat else ""
        t = s["t0"]
        if own in ("whoosh", "pop", "riser"):
            ev.append((t, own, db - (2.0 if own == "riser" else 0.0), 3))
        elif own != "none" and k > 0:
            if s.get("whip_in"):
                ev.append((t, "whip", db, 1))
            elif segs[k - 1]["speaking"] != s["speaking"]:
                ev.append((t, "whoosh", db - 1.0, 1))
        shows_product = s["type"] == "product" or str(s.get("product") or "none").lower() not in ("none", "", "false")
        if shows_product and not seen_product:
            seen_product = True
            if own != "none" and own != "pop" and t > 0.3:
                ev.append((t + 0.08, "pop", db - 1.0, 2))
        if s["role"] == "cta" and first_of_beat and own not in ("none", "riser") and t > 1.8:
            ev.append((t, "riser", db - 2.0, 2))
    if end_f and total_f:
        ev.append((total_f / FPS + 0.08, "pop", db - 1.0, 2))
    # a pop that lands on a whip/whoosh cut comes a moment later, so the two read as cut + reveal, not one smear
    cuts_fx = [e[0] for e in ev if e[1] in ("whip", "whoosh")]
    ev = [((e[0] + 0.25, e[1], e[2], e[3]) if e[1] == "pop" and any(abs(e[0] - c) < 0.2 for c in cuts_fx) else e)
          for e in ev]
    kept = []
    for e in sorted(ev, key=lambda e: (-e[3], e[0])):      # higher priority first, then thin by distance
        if all(abs(e[0] - k[0]) >= (0.6 if e[1] == k[1] else 0.25) or "riser" in (e[1], k[1]) for k in kept):
            kept.append(e)
    return sorted((round(t, 3), n, g) for t, n, g, _ in kept)


def _voice_track(edit: Path, voice: Path, cfg: dict, log) -> tuple:
    """(mono voice at the target loudness, its measured LUFS) — measured once per voice file. With voice_room
    (light / more) the voice then goes through shorts_room: the same voice as if recorded on a phone in a small
    kitchen — same length, same loudness, no delay. Only this bus: voice.mp3 and the lip-sync slices stay dry."""
    meta_f = edit / "voice_loudness.json"
    key = _stat(voice)
    meta = sc.read_json(meta_f, {}) or {}
    if meta.get("key") != key:
        meta = {"key": key, **_loudness(voice)}
        sc.write_json(meta_f, meta)
    v = _decode(voice, 1)[:, 0]
    target = float(cfg.get("lufs") or -14.0)
    if meta.get("I", -70) > -60:
        v = v * np.float32(10 ** ((target - float(meta["I"])) / 20))
    room = _room(cfg.get("voice_room"))
    if room != "off":
        try:
            import shorts_room
            st = {}
            t0 = time.time()
            v = shorts_room.voice_room(v, SR, room, stats=st)
            log(f"edit: room sound '{room}' on the voice ({time.time() - t0:.1f} s, compressor up to "
                f"{st.get('gr_max_db', 0):.1f} dB)")
        except Exception as e:                              # noqa: BLE001 - the dry voice is still a video
            log(f"edit: the room sound was skipped ({str(e)[:120]}) — the voice goes out as it is")
    return v, float(meta.get("I", -70))


def _build_audio(edit: Path, name: str, runs: list, voice: np.ndarray, words: list, bed, sfx_events: list,
                 cfg: dict, log) -> Path:
    """The mixed (unmastered) sound of one export: the voice pieces of its runs (40 ms fades at every join), the bed
    ducked under the words, the effects that fall inside the runs."""
    n = sum(b - a for a, b in runs) * SPF
    out = np.zeros((n, 2), np.float32)
    fade = int(0.04 * SR)
    pos = 0
    mapped_words, mapped_fx = [], []
    for ri, (a, b) in enumerate(runs):
        sa, sb = a * SPF, b * SPF
        piece = np.zeros(sb - sa, np.float32)
        lo, hi = min(sa, len(voice)), min(sb, len(voice))
        if hi > lo:
            piece[: hi - lo] = voice[lo:hi]
        joins_before = ri > 0
        joins_after = ri + 1 < len(runs)
        _fade(piece, fade if joins_before else 0, fade if joins_after else 0)
        out[pos: pos + len(piece)] += piece[:, None]
        off = pos / SR - a / FPS
        for w in words:
            if a / FPS <= (w["t0"] + w["t1"]) / 2 < b / FPS:
                mapped_words.append({"w": w["w"], "t0": max(a / FPS, w["t0"]) + off, "t1": min(b / FPS, w["t1"]) + off})
        for t, nm, g in sfx_events:
            if a / FPS <= t < b / FPS:
                mapped_fx.append((t + off, nm, g))
        pos += len(piece)
    m, bed_meta = None, {"I": -70.0}
    if bed is not None:
        try:                                                # music is a bed, never a reason to lose the video
            m = _decode(bed, 2)
            bed_meta = _loudness(bed)
        except EditError as e:
            log(f"edit: the music cannot be read ({e}) — the {name.replace('_', ' ')} goes out without music")
            m = None
    if m is not None:
        if len(m) < n:
            m = np.concatenate([m, np.zeros((n - len(m), 2), np.float32)])
        m = m[:n]
        if bed_meta["I"] > -60:
            under = float(cfg.get("music_db") or -21.0)
            duck = float(cfg.get("duck_db") or 5.0)
            target = float(cfg.get("lufs") or -14.0)
            gap_gain_db = (target + under + duck) - bed_meta["I"]
            env = _speech_env(mapped_words, n)
            g = np.power(10.0, (gap_gain_db - duck * env) / 20.0).astype(np.float32)
            out += m * g[:, None]
    for t, nm, gdb in mapped_fx:
        snd = _sfx_sound(nm)
        if snd is None:
            continue
        x, key = snd
        start = int(round((t - key) * SR))
        a0, x0 = max(0, start), max(0, -start)
        b0 = min(n, start + len(x))
        if b0 > a0:
            out[a0:b0] += x[x0: x0 + (b0 - a0)] * np.float32(10 ** (gdb / 20))
    path = edit / f"mix_{name}.wav"
    return _write_wav(path, out)


# ── music ──────────────────────────────────────────────────────────────────────
_MOODS = [
    (r"luxur|elegan|premium|chic|refined", "elegant minimal", "quiet"),
    (r"calm|soft|gentle|relax|cozy|tender|intimate|asmr|sleep", "warm acoustic", "quiet"),
    (r"tension|urgent|warning|serious|problem|myth|danger", "light suspense", "dramatic"),
    (r"inspir|hope|motivat|uplift|transform", "hopeful inspiring", "inspiring"),
    (r"energ|excit|hype|upbeat|fun|playful|bright|bold|ugc", "upbeat positive", "inspiring"),
    (r"warm|friendly|honest|natural", "warm acoustic", "quiet"),
]


def _mood(script: dict, cfg: dict) -> tuple:
    """(Epidemic search phrase, local shelf base) for the script's mood."""
    if str(cfg.get("music_mood") or "").strip():
        txt = str(cfg["music_mood"])
        for rx, phrase, base in _MOODS:
            if re.search(rx, txt.lower()):
                return txt.strip()[:40], base
        return txt.strip()[:40], "inspiring"
    mus = script.get("music") if isinstance(script.get("music"), dict) else {}
    voice = script.get("voice") if isinstance(script.get("voice"), dict) else {}
    txt = " ".join(str(x) for x in (mus.get("mood"), voice.get("style_note"), script.get("format_id")) if x).lower()
    for rx, phrase, base in _MOODS:
        if re.search(rx, txt):
            return phrase, base
    return "upbeat lifestyle", "inspiring"


def _epidemic_ok() -> bool:
    if str(os.environ.get("EPIDEMIC") or "").strip().lower() in ("0", "off", "false", "no"):
        return False
    try:
        import epidemic
        epidemic._key()
        return True
    except Exception:                                       # noqa: BLE001 - no key, no module: no Epidemic
        return False


def _dataless(p: Path) -> bool:
    """An iCloud-evicted file (listed, but its bytes are in the cloud): reading it can stall a render."""
    try:
        st = p.stat()
        return st.st_size > 0 and getattr(st, "st_blocks", 1) == 0
    except OSError:
        return True


def _shelf_tracks(base: str) -> list:
    # hidden files are skipped: macOS leaves "._name.mp3" twins on exFAT/FAT drives, and they are not audio
    ok = lambda p: (p.is_file() and not p.name.startswith(".")
                    and p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg", ".flac") and not _dataless(p))
    if not MUSIC_DIR.is_dir():
        return []
    picks = []
    for d in (MUSIC_DIR / "shorts" / base, MUSIC_DIR / "shorts"):
        if d.is_dir():
            picks = sorted(p for p in d.iterdir() if ok(p))
            if picks:
                return picks
    for shelf in sorted(x for x in MUSIC_DIR.iterdir() if x.is_dir()):
        d = shelf / base
        if d.is_dir():
            picks += sorted(p for p in d.iterdir() if ok(p))
    if picks:
        return picks
    return sorted(p for p in MUSIC_DIR.iterdir() if ok(p))


def _recent_ids() -> list:
    d = sc.read_json(Path.home() / ".frontier" / "shorts_music_used.json", {}) or {}
    return [str(x) for x in d.get("ids") or []]


def _remember_id(rid: str) -> None:
    ids = [x for x in _recent_ids() if x != rid] + [rid]
    try:
        sc.write_json(Path.home() / ".frontier" / "shorts_music_used.json", {"ids": ids[-40:]})
    except OSError:
        pass


def _music_choice(job: Path, edit: Path, script: dict, cfg: dict, need_s: float, dry: bool, log) -> dict:
    """Which music this short uses — chosen once and kept (music.json), so a re-run keeps its track."""
    if not cfg.get("music", True):
        return {"source": "none"}
    phrase, base = _mood(script, cfg)
    own = str(cfg.get("music_track") or "").strip()
    key = [own, phrase, base, bool(dry)]
    f = edit / "music.json"
    got = sc.read_json(f, {}) or {}
    if got.get("key") == key and got.get("source"):
        if got["source"] in ("file", "shelf") and not Path(got.get("path", "")).is_file():
            got = {}
        else:
            return got
    choice = None
    if own:
        p = Path(own).expanduser()
        if p.is_file() and _probe(p).get("audio"):
            choice = {"source": "file", "path": str(p), "title": p.stem}
        else:
            log(f"edit: the music track '{own}' is not there or has no readable sound — choosing one")
    if choice is None and not dry and _epidemic_ok():
        try:
            import epidemic
            data = epidemic.call("SearchRecordings", {"query": {"term": phrase}, "first": 20,
                                                      "filter": {"vocals": False,
                                                                 "duration": {"min": int(min(max(need_s, 20), 150) * 1000)}}})
            nodes = epidemic._nodes(data) if isinstance(data, dict) else []
            cands = [(n.get("recording") or n) for n in nodes]
            cands = [r for r in cands if r.get("id")]
            recent = set(_recent_ids())
            fresh = [r for r in cands if r["id"] not in recent] or cands
            if fresh:
                salt = int(hashlib.sha1(job.name.encode("utf-8")).hexdigest(), 16)
                r = fresh[salt % min(4, len(fresh))]
                artists = ", ".join(((c.get("artist") or {}).get("name") or "") for c in r.get("credits") or []
                                    if c.get("role") == "MAIN_ARTIST")
                choice = {"source": "epidemic", "id": r["id"], "title": r.get("title") or "", "artists": artists,
                          "bpm": r.get("bpm"), "phrase": phrase}
                _remember_id(r["id"])
            else:
                log(f"edit: Epidemic found no instrumental for '{phrase}' — using a local track")
        except Exception as e:                              # noqa: BLE001 - music must not cost the video
            log(f"edit: Epidemic search failed ({type(e).__name__}: {str(e)[:120]}) — using a local track")
    if choice is None:
        tracks = _shelf_tracks(base)
        if tracks:
            pick = tracks[0]
            try:
                import sfx
                name = sfx._vary([p.name for p in tracks], f"shorts_{base}", job)
                pick = next((p for p in tracks if p.name == name), tracks[0])
            except Exception:                               # noqa: BLE001 - rotation is a nicety
                salt = int(hashlib.sha1(job.name.encode("utf-8")).hexdigest(), 16)
                pick = tracks[salt % len(tracks)]
            # a damaged file (a broken download, a DRM-protected .m4a) is passed over, not mixed into the video
            for cand in ([pick] + [t for t in tracks if t != pick])[:8]:
                if _probe(cand).get("audio"):
                    choice = {"source": "shelf", "path": str(cand), "title": cand.stem}
                    break
                log(f"edit: the music file {cand.name} has no readable sound — skipping it")
    if choice is None and dry:
        choice = {"source": "standin", "title": "stand-in pad (DRY)"}
    if choice is None:
        log("edit: no music — no Epidemic Sound key and no tracks in assets/music/")
        choice = {"source": "none"}
    choice["key"] = key
    sc.write_json(f, choice)
    return choice


def _pad(seconds: float, seed: int = 7) -> np.ndarray:
    """DRY mode's stand-in bed: a soft, slowly breathing chord (so the mix and the ducking are exercised for free)."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(seed)
    x = np.zeros((n, 2), np.float32)
    for f, a in ((110.0, 0.5), (164.8, 0.35), (220.0, 0.3), (277.2, 0.22), (329.6, 0.2)):
        ph = rng.uniform(0, 2 * np.pi, 2)
        x[:, 0] += a * np.sin(2 * np.pi * f * t + ph[0]).astype(np.float32)
        x[:, 1] += a * np.sin(2 * np.pi * f * 1.002 * t + ph[1]).astype(np.float32)
    x *= (0.75 + 0.25 * np.sin(2 * np.pi * 0.17 * t))[:, None].astype(np.float32)
    x /= np.abs(x).max() + 1e-9
    return x * np.float32(0.3)


def _music_bed(edit: Path, choice: dict, seconds: float, name: str, dry: bool, log, job: Path = None):
    """A bed exactly `seconds` long for one export: Epidemic's own edit to that length (a real ending), else the track
    cut here with a fade; None without music."""
    src = choice.get("source")
    if src in (None, "none"):
        return None
    ms = int(round(seconds * 1000))
    mdir = edit / "music"
    mdir.mkdir(parents=True, exist_ok=True)
    if src == "standin":
        out = mdir / f"standin_{ms}.wav"
        if not out.is_file():
            x = _fade(_pad(seconds), int(0.25 * SR), int(1.2 * SR))
            _write_wav(out, x)
        return out
    if src == "epidemic":
        rid = re.sub(r"[^A-Za-z0-9-]", "", str(choice["id"]))[:12]
        out = mdir / f"ep_{rid}_{ms}.mp3"
        if out.is_file() and out.stat().st_size > 1000:
            return out
        no_edit = mdir / f"ep_{rid}.noedit"                 # the editor failed on this track once: do not wait again
        if not no_edit.exists():
            try:
                import epidemic
                try:
                    epidemic.edit_music(choice["id"], ms, out, timeout_s=240)
                except Exception:                           # noqa: BLE001 - Frontier's other client retries the download
                    import epidemic_sound
                    epidemic_sound._edit(epidemic_sound._MCP(), choice["id"], ms, out)
                if _probe(out).get("dur", 0) > seconds * 0.9:
                    log(f"edit: music for the {name}: Epidemic's edit of '{choice.get('title')}' to {seconds:.1f} s")
                    if job is not None:
                        try:                                # in the cost ledger at $0: it is the subscription's
                            sc.Ledger(job).add("music", "epidemic", seconds, "s", 0.0, measured=True,
                                               note=f"{choice.get('title')} — {choice.get('artists')}"[:120])
                        except Exception:                   # noqa: BLE001 - bookkeeping never stops the edit
                            pass
                    return out
                raise EditError("the edit came back too short")
            except Exception as e:                          # noqa: BLE001 - try the whole track next
                try:
                    out.unlink()
                except OSError:
                    pass
                no_edit.write_text(str(e)[:200], encoding="utf-8")
                log(f"edit: Epidemic could not edit '{choice.get('title')}' to {seconds:.1f} s ({str(e)[:100]}) "
                    f"— cutting the track here")
        full = mdir / f"ep_{rid}_full.mp3"
        try:
            if not (full.is_file() and full.stat().st_size > 1000):
                import epidemic
                epidemic.download_music(choice["id"], full)
            src_file = full
        except Exception as e:                              # noqa: BLE001
            log(f"edit: Epidemic download failed ({str(e)[:100]}) — no music for the {name}")
            return None
    else:
        src_file = Path(choice.get("path", ""))
        if not src_file.is_file():
            log(f"edit: the music file {src_file.name} is gone — no music for the {name}")
            return None
    out = mdir / f"cut_{hashlib.sha1(str(src_file).encode('utf-8')).hexdigest()[:8]}_{ms}.wav"
    if out.is_file() and out.stat().st_size > 1000:
        return out
    fade_out = min(1.5, seconds / 4)
    _ffmpeg(["-stream_loop", "-1", "-i", str(src_file), "-t", f"{seconds:.3f}", "-vn", "-af",
             f"afade=t=in:d=0.25,afade=t=out:st={max(0.0, seconds - fade_out):.3f}:d={fade_out:.3f}",
             "-ar", str(SR), "-ac", "2", "-c:a", "pcm_f32le"], out, timeout=120, what=f"music cut for the {name}", log=log)
    return out


# ── the job's files ────────────────────────────────────────────────────────────
def _packshot(job: Path, cfg: dict):
    p = cfg.get("packshot")
    if p and Path(str(p)).is_file():
        return Path(str(p))
    spec = sc.read_json(job / "run_spec.json", {}) or {}
    b = spec.get("batch")
    if b:
        try:
            d = sc.batch_dir(str(b)) / "product"
            for name in ("packshot.png", "packshot.jpg", "p1.jpg"):
                if (d / name).is_file():
                    return d / name
        except Exception:                                   # noqa: BLE001 - no batch folder: no packshot
            pass
    return None


def _emphasis_by_beat(script: dict, shots: list) -> dict:
    out = {}
    for b in (script or {}).get("beats") or []:
        if isinstance(b, dict):
            out.setdefault(b.get("i"), set()).update(_emph_tokens(b.get("emphasis")))
    for s in shots or []:
        out.setdefault(s.get("beat"), set()).update(_emph_tokens(s.get("emphasis")))
    return {k: v for k, v in out.items() if v}


# ── the edit ───────────────────────────────────────────────────────────────────
def assemble(job, shots=None, voice_mp3=None, words=None, script=None, settings=None, log=print, dry=None,
             packshot=None) -> dict:
    """Cut one short. Every argument but `job` may be None: it is then read from the job folder (shots.json, voice.mp3,
    words.json / subs.srt, script.json; the packshot from the batch's product/ folder). Returns {"master", "ad_cut",
    "teaser", "poster", "post"} (Paths; an export that was not asked for or failed is None) plus "seconds", "loudness",
    "warnings", "music", "runs". Raises EditError when the master cannot be made."""
    log = log or print
    job = Path(os.path.abspath(job))                         # ffmpeg runs inside edit/: every path must be absolute
    if not job.is_dir():
        raise EditError(f"no such video folder: {job}")
    dry = sc.dry(dry)
    cfg = _cfg(settings)
    if packshot and not cfg.get("packshot"):
        cfg["packshot"] = str(packshot)
    edit = job / "edit"
    edit.mkdir(parents=True, exist_ok=True)
    t_start = time.time()
    try:
        free = shutil.disk_usage(job).free
        if free < 2 << 30:
            log(f"edit: warning — only {free / 2 ** 30:.1f} GB free on this disk; a full disk makes renders fail")
    except OSError:
        pass
    shots = shots if shots is not None else sc.load_shots(job)
    script = script if script is not None else (sc.read_json(job / "script.json", {}) or {})
    voice = Path(voice_mp3) if voice_mp3 else job / "voice.mp3"
    if not voice.is_file():
        raise EditError(f"no voice track ({voice.name}) — the voice step has to run first")
    vp = _probe(voice)
    if not vp.get("audio") or vp.get("dur", 0) < 0.3:
        raise EditError(f"the voice track {voice.name} cannot be read")
    words = clean_words(words if words is not None else sc.load_words(job))
    total = vp["dur"]
    words = [w for w in words if w["t0"] < total]
    for w in words:
        w["t1"] = min(w["t1"], total)
    if not words:
        log("edit: warning — no word clock (words.json / subs.srt): no captions, no punch-ins")
    if not shots:
        raise EditError("no shots — the shots step has to run first")
    # the cuts go into the voice's own pauses (Robin 10-16): the word clock's sentence and clause edges are re-read
    # from the track. On the Flow clock the shots ARE the takes, joined where each take's sound ends, so their cuts
    # stay where they are; the pieces themselves are cut on the sound in shorts_flow.
    db = thr = None
    cut_at = {}
    try:
        x16, sr16 = sc.pcm(voice)
        db, thr = sc.loudness_10ms(x16, sr16)
        refined = sc.refine_edges(words, x16, sr16)
        if voice.parent.name != "flow":
            cut_at = _cuts_in_pauses(shots, words, refined)
        moved = sum(1 for a, b in zip(words, refined) if abs(a["t0"] - b["t0"]) + abs(a["t1"] - b["t1"]) > 0.05)
        words = refined
        if moved or cut_at:
            log(f"edit: the cuts sit in the voice's pauses — {moved} word edges re-read from the sound"
                + (f", {sum(1 for n, t in cut_at.items() if t is not None)} cuts placed before their line's first word"
                   if cut_at else ""))
    except Exception as e:                              # noqa: BLE001 - the aligner's clock still cuts the video
        log(f"edit: note — the voice's pauses could not be read ({str(e)[:100]}): cuts follow the word clock")

    # 1. the timeline
    media = _resolve_media(job, edit, shots, log, packshot=_packshot(job, cfg))
    emph = _emphasis_by_beat(script, shots)
    tl = plan_timeline(shots, words, total, media, cfg, emph, cut_at=cut_at, exact_cuts=voice.parent.name == "flow")
    segs, total_f = tl["segments"], tl["total_f"]
    warnings = list(tl["warnings"])
    for s in segs:
        if s["kind"] == "video":
            s["dur"] = (media.get(s["n"]) or {}).get("dur", 0)
    end_f = 0
    if cfg.get("end_card"):
        end_f = max(15, int(round(float(cfg.get("end_card_s") or 1.5) * FPS)))
        pack = _packshot(job, cfg)
        last_img = next((media[s["n"]]["path"] for s in reversed(segs) if media.get(s["n"], {}).get("kind") == "image"),
                        None)
        last_shot = next((x for x in shots if x.get("n") == segs[-1]["n"]), None) if segs else None
        key = _job_path(job, (last_shot or {}).get("keyframe"))
        bg = str(key) if key else last_img
        if pack is None:
            warnings.append("end card: no packshot — the card shows the CTA text only")
        segs.append({"i": len(segs) + 1, "n": None, "type": "card", "role": "endcard", "beat": "__end__",
                     "speaking": False, "f0": total_f, "f1": total_f + end_f, "t0": total_f / FPS,
                     "t1": (total_f + end_f) / FPS, "src": str(pack) if pack else "", "bg": bg or "",
                     "kind": "endcard", "offset": 0.0, "retime": 1.0, "punch": [], "whip_in": False,
                     "whip_out": False, "on_screen": "", "product": "hero", "sfx": "", "matrix": "auto", "text": ""})
    fire = None
    if cfg["look"] == "fire":
        try:
            fire = _fire_prepare(job, edit, segs, words, script, shots, cfg, total_f, end_f, emph, log, dry)
        except Exception as e:                          # noqa: BLE001 - the look never costs the video
            warnings.append(f"FIRE look not applied: {str(e)[:200]}")
            log(f"edit: ⚠ FIRE look not applied ({str(e)[:200]}) — the short is cut in the classic look")
            fire = None
            for s in segs:
                for k in ("fire_shift", "fire_anim", "fire_block"):
                    s.pop(k, None)
    n_talk = sum(1 for s in segs if s["speaking"])
    log(f"edit: {len(segs)} segments over {(total_f + end_f) / FPS:.1f} s — {n_talk} talking, "
        f"{sum(1 for s in segs if s['punch'])} with punch-ins, {sum(1 for s in segs if s['whip_in'])} whips, "
        f"{sum(1 for s in segs if s['kind'] in ('image', 'standin', 'packshot'))} from stills")
    for w_ in warnings:
        log(f"edit: note — {w_}")

    # 2. captions (planned first: the caption pass and the exports are cached on what they are made of)
    all_f = total_f + end_f
    seg_view = [s for s in segs if s["kind"] != "endcard"]
    cap_cfg = dict(cfg, caption_style="none", beat_cards=False) if fire else cfg
    ass_text, boxes, cap_stats = build_captions(words, seg_view, total_f, script, cap_cfg, emph, end_f=end_f)
    if fire:
        cap_stats["style"] = "fire"
        cap_stats["cards"] = len(fire["scene"]["captions"])
        cap_stats["emphasis"] = sum(1 for c in fire["scene"]["captions"] for w in c["words"] if w.get("em"))
    for b in boxes:
        if b[1] < SAFE[0] - 2 or b[3] > SAFE[2] + 2 or b[2] < SAFE[1] - 2 or b[4] > SAFE[3] + 2:
            warnings.append(f"{b[0]} text reaches outside the safe zone ({int(b[1])},{int(b[2])})-({int(b[3])},{int(b[4])})")
    shown = " ".join([w["w"] for w in words] + [str((script.get("hook") or {}).get("on_screen") or ""),
                                                 str((script.get("cta") or {}).get("on_screen") or "")]
                     + [str(s.get("on_screen") or "") for s in seg_view])
    style_faces = {"editorial": ("sans", "serif_i"), "punch": ("heavy",), "clean": ("semi", "sans"),
                   "none": ("sans",)}[cap_cfg["caption_style"]]
    missing = {k: v for k, v in fonts_report(shown).items() if v and k in style_faces}
    if cap_stats.get("system_face"):
        log(f"edit: captions drawn in the system font {cap_stats['system_face']} (the bundled fonts have no "
            f"letters for this script)")
    elif missing:
        warnings.append("letters the bundled caption fonts lack are left to a system font — check the captions: "
                        + "; ".join(f"{FACES[k].family}: {v[:30]}" for k, v in missing.items()))
    log(f"edit: captions {cap_stats['style']} — {cap_stats['cards']} cards, {cap_stats['emphasis']} emphasis words"
        + (", hook card" if cap_stats["hook"] else "")
        + (f", {cap_stats['beat_cards']} beat cards" if cap_stats["beat_cards"] else "")
        + (f", label '{cap_stats['label']}'" if cap_stats["label"] else ""))
    seg_sigs = [_seg_sig(s) for s in segs]
    cap_sig = _sig([seg_sigs, _sig(ass_text), all_f, VERSION] + ([fire["key"]] if fire else []))
    captioned = edit / "captioned.mp4"

    # the exports' plans and signatures
    runs_by = plan_exports(seg_view, words, total_f, end_f, cfg)
    if db is not None and len(db):
        # every cut, checked on the sound: a picture cut or a cut-down edge inside a word is said out loud in the log
        cuts = [("master", s["f0"] / FPS) for s in seg_view[1:]]
        for name, runs in runs_by.items():
            if name != "master":
                cuts += [(name, a / FPS) for a, b in runs if 0 < a < total_f] + \
                        [(name, b / FPS) for a, b in runs if 0 < b < total_f]
        # loud AND at a word: a Flow payoff's own sound (a spoon, a pour) ending on a cut is not speech
        on_speech = sorted({(n, round(t, 2)) for n, t in cuts if _speech_at(db, thr, t)
                            and any(w["t0"] - 0.15 < t < w["t1"] + 0.15 for w in words)})
        for n, t in on_speech[:6]:
            warnings.append(f"{n.replace('_', ' ')}: a cut at {t:.2f} s lands on speech")
        log(f"edit: cuts checked on the sound — {len(cuts)} cuts, "
            + (f"{len(on_speech)} on speech" if on_speech else "all in pauses"))
    sfx_events = plan_sfx(segs, cfg, end_f, total_f)
    if fire and cfg.get("sfx", True):
        sfx_events = _fire_sfx(sfx_events, fire, edit, all_f, cfg, log)
    wanted = ["master"] + [x for x in ("ad_cut", "teaser") if x in cfg["exports"]]
    files = {"master": job / "video.mp4", "ad_cut": job / "ad_cut.mp4", "teaser": job / "teaser.mp4"}
    for x in ("ad_cut", "teaser"):                          # a cut no longer asked for is an earlier master's: it goes
        if x not in wanted:
            try:
                files[x].unlink()
            except OSError:
                pass
            _unstamp(edit, files[x])
    choice = _music_choice(job, edit, script, cfg, all_f / FPS, dry, log)
    bed_key = {k: v for k, v in choice.items() if k in ("source", "id", "path")}
    word_key = [(w["w"], round(w["t0"], 3), round(w["t1"], 3)) for w in words]
    mix_key = {k: cfg.get(k) for k in ("music_db", "duck_db", "lufs", "true_peak", "sfx_db", "voice_room")}
    try:
        import shorts_room
        mix_key["room_v"] = shorts_room.VERSION if cfg["voice_room"] != "off" else ""
    except Exception:                                       # noqa: BLE001
        mix_key["room_v"] = "none"
    mix_key["audio_v"] = AUDIO_VERSION
    plans = {}
    for name in wanted:
        runs = runs_by.get(name) or []
        a_sig = _sig([_stat(voice), runs, word_key, bed_key, sfx_events, mix_key, VERSION])
        plans[name] = {"runs": runs, "n_f": sum(b - a for a, b in runs), "a_sig": a_sig,
                       "x_sig": _sig([cap_sig, a_sig, runs, cfg.get("crf"), cfg.get("preset"), VERSION])}
    every_fresh = all(_fresh(edit, files[nm], pl["x_sig"]) and _readable(files[nm]) for nm, pl in plans.items())

    if every_fresh:
        log("edit: cached — every export is up to date")
    else:
        # 3. segments
        seg_files = []
        for k, s in enumerate(segs):
            if not (_fresh(edit, edit / f"seg_{s['i']:02d}.mp4", seg_sigs[k])):
                log(f"edit: shot {k + 1}/{len(segs)} — {s['type']}, {(s['f1'] - s['f0']) / FPS:.1f} s"
                    + (f", from {s['kind']}" if s["kind"] != "video" else "")
                    + (", punch-in" if s["punch"] else ""))
            seg_files.append(_render_segment(s, edit, log))
        lst = edit / "segments.txt"
        lst_text = "ffconcat version 1.0\n" + "".join(f"file '{p.name}'\nduration {(s['f1'] - s['f0']) / FPS:.6f}\n"
                                                        for p, s in zip(seg_files, segs))
        if not lst.is_file() or lst.read_text(encoding="utf-8") != lst_text:
            lst.write_text(lst_text, encoding="utf-8")
        ass = edit / "captions.ass"
        if not ass.is_file() or ass.read_text(encoding="utf-8") != ass_text:
            ass.write_text(ass_text, encoding="utf-8")
        # 4. captions, burnt in one single-input pass
        if not (_fresh(edit, captioned, cap_sig) and _readable(captioned)):
            _unstamp(edit, captioned)
            for p in seg_files:
                if not _readable(p):
                    raise EditError(f"{p.name} cannot be read back (disk or iCloud trouble) — delete it and run the "
                                    f"edit again")
            vf = f"subtitles=captions.ass{_fontsdir_opt()},format=yuv420p,{_SETPARAMS}"
            if fire:
                _fire_burn(edit, seg_files, fire, all_f, captioned, vf, "Dialogue:" in ass_text, log)
            else:
                try:
                    _ffmpeg(["-reinit_filter", "0", "-f", "concat", "-safe", "0", "-i", "segments.txt", "-vf", vf]
                            + _enc_inter(all_f), captioned, timeout=180 + 8 * all_f / FPS, what="captions", log=log,
                            cwd=edit, verify=_expect_frames(all_f))
                except EditError as e:
                    # the join is the suspect: join the segments with the concat filter first, then burn on that one file
                    log(f"edit: {e} — joining the segments another way")
                    picture = edit / "picture.mp4"
                    ins = []
                    for p in seg_files:
                        ins += ["-i", p.name]
                    graph = "".join(f"[{k}:v]" for k in range(len(seg_files))) + f"concat=n={len(seg_files)}:v=1:a=0[v]"
                    _ffmpeg(ins + ["-filter_complex", graph, "-map", "[v]"] + _enc_inter(all_f), picture,
                            timeout=180 + 8 * all_f / FPS, what="segment join", log=log, cwd=edit,
                            verify=_expect_frames(all_f))
                    _ffmpeg(["-reinit_filter", "0", "-i", "picture.mp4", "-vf", vf] + _enc_inter(all_f), captioned,
                            timeout=180 + 8 * all_f / FPS, what="captions", log=log, cwd=edit, verify=_expect_frames(all_f))
            _stamp(edit, captioned, cap_sig)
        else:
            log("edit: cached — captioned picture")

    # 5. sound and exports
    voice_arr = None
    prev = sc.read_json(edit / "exports.json", {}) or {}
    result = {"master": None, "ad_cut": None, "teaser": None, "poster": None, "post": None, "seconds": {},
              "loudness": {}, "warnings": warnings, "music": {k: v for k, v in choice.items() if k != "key"},
              "runs": {k: runs_by.get(k) for k in wanted}}
    for name in wanted:
        pl = plans[name]
        runs, n_f = pl["runs"], pl["n_f"]
        out = files[name]
        if n_f <= 0:
            warnings.append(f"{name}: nothing to cut")
            continue
        if _fresh(edit, out, pl["x_sig"]) and _readable(out):
            if not every_fresh:
                log(f"edit: cached — {out.name}")
            result[name] = out
            result["seconds"][name] = round(n_f / FPS, 3)
            result["loudness"][name] = (prev.get(name) or {}).get("loudness")
            continue
        _unstamp(edit, out)
        log(f"edit: export {wanted.index(name) + 1}/{len(wanted)} — {out.name}, {n_f / FPS:.1f} s")
        try:
            mastered = edit / f"audio_{name}.wav"
            if not _fresh(edit, mastered, pl["a_sig"]):
                _unstamp(edit, mastered)
                if voice_arr is None:
                    voice_arr, _voice_i = _voice_track(edit, voice, cfg, log)
                try:                                        # a music file that cannot be cut never costs the video
                    bed = _music_bed(edit, choice, n_f / FPS, name.replace("_", " "), dry, log, job=job)
                except EditError as e:
                    bed = None
                    warnings.append(f"{name}: no music — {e}")
                    log(f"edit: no music under the {name.replace('_', ' ')} — {e}")
                mix = _build_audio(edit, name, runs, voice_arr, words, bed, sfx_events, cfg, log)
                loud = _master_audio(mix, mastered, cfg, log, name.replace("_", " "))
                try:
                    mix.unlink()
                except OSError:
                    pass
                _stamp(edit, mastered, pl["a_sig"])
                sc.write_json(edit / f"audio_{name}.json", loud)
            loud = sc.read_json(edit / f"audio_{name}.json", {}) or {}
            if runs == [(0, all_f)]:
                vmap = ["-map", "0:v"]
            else:
                sel = "+".join(f"between(n,{a},{b - 1})" for a, b in runs)
                vmap = ["-filter_complex", f"[0:v]select='{sel}',setpts=N/({FPS}*TB)[v]", "-map", "[v]"]
            label = ai_label(script.get("language") or cfg.get("language"))
            args = (["-reinit_filter", "0", "-i", str(captioned), "-i", str(mastered)] + vmap +
                    ["-map", "1:a", "-c:v", "libx264", "-preset", str(cfg.get("preset") or "medium"),
                     "-crf", str(int(cfg.get("crf") or 19)), "-profile:v", "high", "-level:v", "4.2",
                     "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", str(2 * FPS), "-frames:v", str(n_f)] + _COLOR_OUT +
                    ["-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-ac", "2", "-movflags", "+faststart",
                     "-metadata", f"comment={label} (Frontier short)"] + _threads() + ["-f", "mp4"])

            def verify(p, n_f=n_f):
                bad = _expect_frames(n_f)(p)
                if bad:
                    return bad
                pr = _probe(p)
                if not pr.get("audio"):
                    return "no sound in the export"
                if abs(pr.get("dur", 0) - n_f / FPS) > 0.1:
                    return f"{pr.get('dur', 0):.2f} s instead of {n_f / FPS:.2f} s"
                return ""
            _ffmpeg(args, out, timeout=240 + 15 * n_f / FPS, what=f"{name.replace('_', ' ')} export", log=log,
                    verify=verify)
            try:                                            # what the platform will measure: the encoded file
                fin = _loudness(out)
                loud = {"I": round(fin["I"], 2), "TP": round(fin["TP"], 2)}
            except EditError:
                pass
            _stamp(edit, out, pl["x_sig"])
            result[name] = out
            result["seconds"][name] = round(n_f / FPS, 3)
            result["loudness"][name] = loud
            log(f"edit: {out.name} — {n_f / FPS:.1f} s, {loud.get('I', 0):.1f} LUFS, {loud.get('TP', 0):.1f} dBTP"
                + ("" if name == "master" else f", {len(runs)} piece{'s' if len(runs) != 1 else ''}"))
        except EditError as e:
            if name == "master":
                raise
            warnings.append(f"{name}: {e}")
            try:                                            # an earlier run's cut must not pass for this master's
                out.unlink()
            except OSError:
                pass
            log(f"edit: the {name.replace('_', ' ')} was not made — {e}")
    for k in wanted:
        if result.get(k):
            prev[k] = {"seconds": result["seconds"].get(k), "loudness": result["loudness"].get(k), "runs": runs_by.get(k)}
    sc.write_json(edit / "exports.json", prev)

    # poster: the first frame with the hook text on it
    poster = job / "poster.jpg"
    p_sig = _sig([_stat(result["master"]), VERSION])
    if not _fresh(edit, poster, p_sig):
        t = 0.5 if cap_stats["hook"] else 0.0
        t = min(t, max(0.0, all_f / FPS - 0.1))
        try:
            _ffmpeg(["-ss", f"{t:.3f}", "-i", str(result["master"]), "-frames:v", "1", "-q:v", "2", "-f", "image2"],
                    poster, timeout=60, what="poster", log=log)
            _stamp(edit, poster, p_sig)
        except EditError as e:
            warnings.append(f"poster: {e}")
            try:                                            # an earlier master's poster must not pass for this one's
                poster.unlink()
            except OSError:
                pass
            _unstamp(edit, poster)
    result["poster"] = poster if poster.is_file() else None

    # post.txt
    post = job / "post.txt"
    txt = post_text(script, cfg)
    try:
        if not post.is_file() or post.read_text(encoding="utf-8") != txt:
            tmp = post.with_name(".post.txt.part")
            tmp.write_text(txt, encoding="utf-8")
            tmp.replace(post)
        result["post"] = post
    except OSError as e:
        warnings.append(f"post.txt: {e}")

    # every export is made: the full-length intermediates that one pass rebuilds go (≈ half of edit/, several hundred
    # MB for a 45-s short — a batch of 20 would otherwise leave gigabytes behind); the per-shot segments stay, so a
    # caption-style change still re-burns only the captions
    if all(result.get(k) for k in wanted):
        freed = _drop_bulk(edit, keep_segs=[f"seg_{s['i']:02d}.mp4" for s in segs])
        if freed > 50 << 20:
            log(f"edit: {freed / 2 ** 20:.0f} MB of intermediates removed")

    sc.write_json(edit / "report.json", {
        "version": VERSION, "made": time.strftime("%Y-%m-%dT%H:%M:%S"), "dry": dry, "seconds": result["seconds"],
        "loudness": result["loudness"], "music": result["music"], "captions": cap_stats, "sfx": sfx_events,
        "runs": result["runs"], "warnings": warnings, "look": cfg["look"],
        "fire": fire["report"] if fire else None,
        "segments": [{k: s.get(k) for k in ("i", "n", "type", "role", "beat", "t0", "t1", "kind", "offset", "retime",
                                            "punch", "whip_in", "whip_out")} for s in segs]})
    log(f"edit: done in {time.time() - t_start:.0f} s — " + ", ".join(f"{k} {v:.1f} s" for k, v in result["seconds"].items()))
    return result


def _fire_prepare(job: Path, edit: Path, segs: list, words: list, script: dict, shots: list, cfg: dict, total_f: int,
                  end_f: int, emph: dict, log, dry) -> dict:
    """The FIRE look's plan for this cut: the director's blocks, the real objects they need, their times on the
    master clock, the caption cards and the overlay scene (shorts_fire). Marks the split segments (fire_shift)."""
    import shorts_fire as sf
    p = sf.plan(job, segs, words, script, shots, cfg, log=log, dry=dry)
    descs = []
    for b in p.get("blocks") or []:
        pn = b.get("panel") or {}
        for it in (pn.get("items") or []) + [pn.get("result"), pn.get("from"), pn.get("to")]:
            if isinstance(it, dict) and it.get("object") and it["object"] != "@product":
                descs.append(it["object"])
    objects = sf.objects_for(descs, log=log, dry=dry)
    paid = [(d, g) for d, g in objects.items() if not g.get("cached") and g.get("usd")]
    if paid:
        led = sc.Ledger(job)
        for d, g in paid:
            led.add("fire", "kie nano-banana-2-1 + cut-out", 1, "object", g["usd"], note=d[:80])
    blocks = sf.layout(p, segs, words, job, objects, packshot=_packshot(job, cfg))
    for k, s in enumerate(segs):                        # the paper's slide is the transition: no whip on top of it
        if s.get("fire_anim"):
            s["whip_in"] = False
            if k > 0:
                segs[k - 1]["whip_out"] = False
    by_beat = emph or {}

    def is_emph(w):
        mid = (w["t0"] + w["t1"]) / 2
        seg = next((s for s in segs if s["t0"] <= mid < s["t1"]), None)
        return bool(seg) and sc.norm_word(w["w"]) in (by_beat.get(seg.get("beat")) or ())
    caps = sf.caption_cards(words, [s for s in segs if s["kind"] != "endcard"], blocks, emph_fn=is_emph)
    dark = sf.mark_bright(caps, segs, log=log)
    if dark:
        log(f"edit: FIRE — {dark} caption card(s) over a bright picture drawn dark")
    scene = sf.scene(blocks, caps, (total_f + end_f) / FPS, script.get("language") or cfg.get("language") or "")
    split_s = sum(b["t1"] - b["t0"] for b in blocks)
    log(f"edit: FIRE — {len(blocks)} split blocks, {split_s:.1f} s of {total_f / FPS:.1f} s ("
        + ", ".join(f"{b['template']} {b['t0']:.1f}–{b['t1']:.1f}" for b in blocks) + f"), {len(caps)} caption cards")
    return {"plan": p, "blocks": blocks, "scene": scene, "key": sf._overlay_key(scene, total_f + end_f),
            "report": sf.blocks_report(blocks)}


def _fire_sfx(events: list, fire: dict, edit: Path, all_f: int, cfg: dict, log) -> list:
    """The edit's own sounds plus the ones the FIRE graphics ask for; a cut whoosh/whip next to a block opening (which
    brings its own whoosh) is dropped."""
    import shorts_fire as sf
    got = sf.page_events(fire["scene"], edit, all_f, log=log)
    opens = [b["t0"] for b in fire["blocks"] if b["enter"] == "slide"]
    keep = [e for e in events if not (e[1] in ("whoosh", "whip") and any(abs(e[0] - t) < 0.35 for t in opens))]
    return sorted(keep + sf.sfx_events(got, float(cfg.get("sfx_db") or -18.0)))


def _fire_burn(edit: Path, seg_files: list, fire: dict, all_f: int, captioned: Path, vf: str, has_ass: bool, log):
    """FIRE: the segments joined (concat filter) and the overlay laid over them in one pass; the ASS text that is left
    (label, hook card, end card — when switched on) burnt after it in a single-input pass."""
    import shorts_fire as sf
    ov = sf.render_overlay(fire["scene"], edit, all_f, log=log)
    target = edit / "fire_pic.mp4" if has_ass else captioned
    ins = []
    for p in seg_files:
        ins += ["-i", p.name]
    n = len(seg_files)
    graph = ("".join(f"[{k}:v]" for k in range(n)) + f"concat=n={n}:v=1:a=0[pic];"
             f"[{n}:v]scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[o];"
             f"[pic][o]overlay=0:{sf.Y0}:format=auto:eof_action=pass,format=yuv420p,{_SETPARAMS}[v]")
    _ffmpeg(ins + ["-i", str(Path(ov["path"]).resolve()), "-filter_complex", graph, "-map", "[v]"] + _enc_inter(all_f), target,
            timeout=240 + 10 * all_f / FPS, what="FIRE picture", log=log, cwd=edit, verify=_expect_frames(all_f))
    if has_ass:
        _ffmpeg(["-reinit_filter", "0", "-i", target.name, "-vf", vf] + _enc_inter(all_f), captioned,
                timeout=180 + 8 * all_f / FPS, what="captions", log=log, cwd=edit, verify=_expect_frames(all_f))


def _drop_bulk(edit: Path, keep_segs=()) -> int:
    """After a complete edit: delete what one ffmpeg pass makes again (the captioned picture, the joined picture, the
    sound files, music cut here) and the segments of shots no longer in the plan. Bytes freed."""
    keep = set(keep_segs)
    files = ([edit / "captioned.mp4", edit / "picture.mp4"] + list(edit.glob("*.wav"))
             + [p for p in edit.glob("seg_*.mp4") if p.name not in keep]
             + list((edit / "music").glob("cut_*.wav")) + list((edit / "music").glob("standin_*.wav")))
    freed = 0
    for p in files:
        try:
            if p.is_file():
                size = p.stat().st_size
                p.unlink()
                freed += size
                _unstamp(edit, p)
        except OSError:                                     # Windows: open in a player — it goes next time
            pass
    return freed


def clean_intermediates(job) -> int:
    """Delete the big files in <job>/edit/ once the exports are published (the small plans and reports stay).
    Returns the bytes freed. A later re-run simply renders them again."""
    edit = Path(job) / "edit"
    freed = 0
    if not edit.is_dir():
        return 0
    for p in list(edit.glob("seg_*.mp4")) + list(edit.glob("*.wav")) + [edit / "captioned.mp4", edit / "picture.mp4"]:
        try:
            if p.is_file():
                freed += p.stat().st_size
                p.unlink()
                _unstamp(edit, p)
        except OSError:
            pass
    return freed


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    if not a:
        print(__doc__)
        raise SystemExit(0)
    jobdir = Path(a[0]).expanduser()
    spec = sc.read_json(jobdir / "run_spec.json", {}) or {}
    # the settings the video was queued with (what the queue's run used), else the batch's current ones
    batch_settings = spec.get("settings") if isinstance(spec.get("settings"), dict) else {}
    if not batch_settings and spec.get("batch"):
        try:
            batch_settings = (sc.read_json(sc.batch_dir(spec["batch"]) / "batch.json", {}) or {}).get("settings") or {}
        except Exception:                                   # noqa: BLE001
            batch_settings = {}
    res = assemble(jobdir, settings=batch_settings, dry=True if "--dry" in sys.argv else None)
    print(json.dumps({k: (str(v) if isinstance(v, Path) else v) for k, v in res.items()}, indent=1, ensure_ascii=False,
                     default=str))
