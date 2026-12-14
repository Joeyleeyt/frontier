"""3D JOB SPLIT + 3D-to-FOOTAGE BRIDGES (VISUAL_SYSTEMS.md §3.1-3.2, §3.6) with GPU-free 2.5D fallbacks.

Job split (LAW across y03/y04/y06/y09/y10/y15): 3D = events nobody filmed (actions, mechanisms, private rooms, the past
as it happened); real photo = WHO; archival clip = context / aftermath / the real place; map = reasoning, distance,
time passing; cards = structure. A block with a real witness voice has NO 3D. 3D is an OPTION (default off): with it
off, every '3d' decision becomes a 2.5D bridge below, never an AI face of a real person.

Bridges (each: when, the 3D-ON recipe for threed, and the CPU fallback here):
  reconstruct_then_prove  every 3D run ends on the real photo/clip/article of the same thing within <= 2 s (law)
  render_becomes_evidence a render posed like the archival photo, graded toward it (luma shift < 15 L), 8 f dissolve
  evidence_table          real prints on a dark desk, one warm practical, shallow DOF, light passing across the print
  screen_in_world         archival film on a cinema screen / a CRT on a table (containers.crt_room)
  photo_push_through      a pinned photo that IS the next shot's first frame: 6 f push, 2 f dissolve
  model_to_world          the chapter's hero object on a plinth, the world dissolves in round it (3D only)
  reticle_carry           the map's route-end ellipse becomes a screen-locked reticle across the dissolve
  shared_hub              3D sky = the graphics plate colour; every fade passes through one hub colour
  same_object             the archival photo becomes a prop, then the same photo flat (callback)
  disclosure              "Visual reconstruction. Details may vary." top-right ~13 px @ 75 % white on every reconstruction
"""
from __future__ import annotations

import math
import re

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

from visual6 import families as FAM

# ---------------------------------------------------------------- job split
_EVENT = r"\b(killed|kill\w*|beat(en)?|shot|stabb\w*|poison\w*|strangl\w*|exploded|explosion|sank|sinking|flooded|" \
         r"crash\w*|collapsed|burn\w*|escap\w*|smuggl\w*|broke into|stole|kidnapp\w*|tortur\w*|executed|hid|hidden|" \
         r"secret(ly)?|behind closed doors|in private|that night|alone in|inside the|mechanism|how it works|engine|" \
         r"valve|hull|reactor|chamber|tunnel|bunker|dissolv\w*)\b"
# the same events in Czech / Polish / German (stems; Frontier voices cs/pl/de films)
_EVENT_X = r"(zabil|zabit|zastřel|uprchl|utekl|výbuch|vybuch|explodov|potopil|havarov|unesl|mučil|popravil|tajně|v noci|" \
           r"uvnitř|zabił|zastrzel|uciekł|ucieczk|wybuch|eksplo|zatonął|porwał|tortur|stracon|potajemnie|w nocy|wewnątrz|" \
           r"getötet|erschoss|\bfloh\b|flucht|explodier|explosion|\bsank\b|entführ|gefoltert|hingerichtet|heimlich|nachts|im inneren)"
_WHO = r"\b(he|she|his|her|named|called|the (man|woman|leader|president|general|officer|dictator|son|daughter|wife))\b"
_CONTEXT = r"\b(crowds?|streets?|today|years later|aftermath|the city|the country|people|protest\w*|ruins|footage|" \
           r"news|reported|cameras?)\b"
_STRUCT = r"^(chapter|part|in \d{4}|\d{4}\.|on \w+ \d{1,2}, \d{4})"
_NAME = re.compile(r"\b[A-Z][a-z]+(?:\s[A-Z][a-z]+)+\b")


def medium_for(sentence: str, tags=(), n_places: int = 0, threed: bool = False, witness_block: bool = False) -> dict:
    """-> {"medium": 3d|bridge25d|photo|archival|map|card|footage, "why"}. tags = beat tags from job/beats.json."""
    s, tags = sentence or "", {t.upper() for t in (tags or ())}
    low = s.lower()
    if witness_block or "QUOTE" in tags:
        return {"medium": "archival", "why": "a real voice: never 3D over a witness (y06 00:46.7-01:09.8)"}
    if re.search(_STRUCT, low) or tags & {"CHAPTER"}:
        return {"medium": "card", "why": "structure: chapter/date/number"}
    if n_places >= 1:
        st = FAM.sentence_type(s, n_places)
        if st in ("JOURNEY", "LIST", "FLOW", "ALLIANCE", "POLAR", "GLOBAL", "MECHANISM"):
            return {"medium": "map", "why": f"geography is the information ({st})"}
    if re.search(_EVENT, low) or re.search(_EVENT_X, low):
        return {"medium": "3d" if threed else "bridge25d", "why": "an event nobody filmed"
                + ("" if threed else " (3D off: a 2.5D bridge, real material carries it)")}
    if _NAME.search(s) or re.search(_WHO, low):
        return {"medium": "photo", "why": "WHO: identity comes from a real photo, never a 3D double"}
    if re.search(_CONTEXT, low):
        return {"medium": "archival", "why": "context / aftermath / the real place"}
    return {"medium": "footage", "why": "default: real footage"}


def pair_proofs(shots: list, max_gap: float = 2.0) -> list:
    """reconstruct-then-prove: every 3D/bridge run must be followed by real material within max_gap s.
    shots = [{t0, t1, medium, subject}] -> problems [{at, fix}]"""
    out = []
    real = ("photo", "archival", "page", "footage")
    for i, s in enumerate(shots):
        if s.get("medium") not in ("3d", "bridge25d"):
            continue
        if i + 1 < len(shots) and shots[i + 1].get("medium") in ("3d", "bridge25d"):
            continue                                                 # the run goes on
        nxt = next((x for x in shots[i + 1:] if x.get("medium") in real), None)
        if not nxt or nxt["t0"] - s["t1"] > max_gap:
            out.append({"at": s["t1"], "fix": "end the run on the real photo/clip of the same subject (<= 2 s) or tag "
                        "it symbolic with a disclosure", "subject": s.get("subject")})
    return out


BRIDGES = {
    "reconstruct_then_prove": {"refs": "y06 06:54.3, 21:54.9, 31:33.9", "threed": "any", "fallback": "match_dissolve"},
    "render_becomes_evidence": {"refs": "y09 00:27", "threed": "pose_from_photo", "fallback": "match_dissolve"},
    "evidence_table": {"refs": "y06 00:26.6-00:35.1", "threed": "evidence_table", "fallback": "evidence_table"},
    "screen_in_world": {"refs": "y09 00:14; y15 04:55", "threed": "cinema_hall | crt_room", "fallback": "cinema_screen"},
    "photo_push_through": {"refs": "y10 00:38.0-00:38.7", "threed": "pinned_photo_first_pose", "fallback": "push_through"},
    "model_to_world": {"refs": "y03 05:28.0-05:28.8", "threed": "plinth_index", "fallback": "evidence_table"},
    "reticle_carry": {"refs": "y03 00:58.5-00:59.8", "threed": "reticle_on_figure", "fallback": "reticle_carry"},
    "shared_hub": {"refs": "y15 x-ray sky #19383A vs plate #1B3C3E", "threed": "sky = plate colour", "fallback": "hub_fade"},
    "same_object": {"refs": "y06 02:29.4-02:31.3", "threed": "photo_as_prop", "fallback": "print_paper"},
    "disclosure": {"refs": "y03 03:26, 09:01", "threed": "every reconstruction", "fallback": "disclosure"},
}


# ---------------------------------------------------------------- 2.5D fallbacks (CPU, numpy/OpenCV, frames RGB uint8)
W, H = 1920, 1080
_C = {}


def _desk(seed=21):
    """a dark wooden desk lit by one warm practical top-left (y06 evidence table, warm amber world)"""
    if ("desk", seed) not in _C:
        y, x = np.mgrid[0:H, 0:W].astype(np.float32)
        rng = np.random.default_rng(seed)
        n = cv2.resize(rng.random((H // 6, W // 40)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
        grain = 0.6 * np.sin(y / 6.0 + 7 * n) + 0.4 * n                     # the grain runs along the desk
        base = (20 + 9 * grain)[..., None] * np.array([1.25, 0.9, 0.62], np.float32)
        lamp = np.exp(-(((x - 260) / 900) ** 2 + ((y - 120) / 650) ** 2))[..., None] * np.array([70, 44, 18], np.float32)
        _C[("desk", seed)] = base + lamp
    return _C[("desk", seed)].copy()


def evidence_table(photo, t, dur=6.0, focus=0.55):
    """a real print lying on the desk, seen at ~35 deg; shallow DOF away from the focus line; a band of light passes
    across the print; slow push (y06 00:26.6-00:35.1). photo = RGB uint8."""
    out = _desk()
    ph, pw = photo.shape[:2]
    s = 900 / max(pw, ph)
    w, h = int(pw * s), int(ph * s)
    card = np.full((h + 36, w + 36, 3), 232, np.float32)
    card[18:-18, 18:-18] = cv2.resize(photo, (w, h), interpolation=cv2.INTER_AREA)
    ch, cw = card.shape[:2]
    # lying on the table: the far edge narrower and higher (perspective), turned 4 deg
    cx, cy = W * 0.54, H * 0.56
    top, bot = 0.74, 1.0
    q = np.float32([[cx - cw * top / 2, cy - ch * 0.36], [cx + cw * top / 2, cy - ch * 0.36],
                    [cx + cw * bot / 2, cy + ch * 0.42], [cx - cw * bot / 2, cy + ch * 0.42]])
    a = math.radians(4)
    R = np.float32([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    q = (q - [cx, cy]) @ R.T + [cx, cy]
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [cw, 0], [cw, ch], [0, ch]]), q.astype(np.float32))
    warped = cv2.warpPerspective(card, M, (W, H), flags=cv2.INTER_LINEAR)
    m = cv2.warpPerspective(np.ones((ch, cw), np.float32), M, (W, H), flags=cv2.INTER_LINEAR)
    shadow = cv2.GaussianBlur(m, (0, 0), 16)
    out = out * (1 - 0.55 * np.roll(shadow, (14, 10), (0, 1))[..., None])
    u = t / max(dur, 0.1)
    band = np.exp(-((np.arange(W, dtype=np.float32) - (W * (-0.2 + 1.4 * u))) / 240.0) ** 2)
    lit = warped * (0.82 + 0.30 * band[None, :, None]) * np.array([1.06, 1.0, 0.9], np.float32)   # warm practical
    out = out * (1 - m[..., None]) + lit * m[..., None]
    # shallow DOF: blur grows with distance from the focus line
    yy = np.arange(H, dtype=np.float32)[:, None, None] / H
    dof = np.clip(np.abs(yy - focus) / 0.42, 0, 1)
    out = out * (1 - dof) + cv2.GaussianBlur(out, (0, 0), 7) * dof
    k = 1 + 0.010 * t                                                                     # slow dolly ~1 %/s
    Mz = np.float32([[k, 0, (1 - k) * W / 2], [0, k, (1 - k) * H / 2]])
    out = cv2.warpAffine(np.clip(out, 0, 255).astype(np.uint8), Mz, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    from visual6 import optics as OPT
    return OPT.vignette(out, 0.55, 3.0, 0.15)


def cinema_screen(frame, t):
    """archival film on a cinema screen in a dark hall: screen quad, projector haze cone, seat-back silhouettes in
    the foreground, light spill (y09 00:14)"""
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    hall = (8 + 6 * np.exp(-((x - W / 2) / 900) ** 2 - ((y - 300) / 500) ** 2))[..., None] * np.array([1.0, 0.95, 1.05])
    q = np.float32([[470, 110], [1450, 130], [1440, 640], [480, 655]])                  # screen, slightly off-axis
    fh, fw = frame.shape[:2]
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [fw, 0], [fw, fh], [0, fh]]), q)
    scr = cv2.warpPerspective(frame.astype(np.float32), M, (W, H), flags=cv2.INTER_LINEAR)
    m = cv2.warpPerspective(np.ones((fh, fw), np.float32), M, (W, H), flags=cv2.INTER_LINEAR)
    mean = (scr * m[..., None]).sum((0, 1)) / max(1.0, m.sum())
    spill = cv2.GaussianBlur(m, (0, 0), 120)[..., None] * mean * 0.55                         # the screen lights the hall
    out = hall + spill + scr * 0.92 * m[..., None]
    # projector haze: a faint beam widening from behind the audience toward the screen
    beam = np.clip(1 - np.abs(x - W / 2) / (120 + 0.9 * (H - y)), 0, 1) * np.clip((y - 150) / 900, 0, 1)
    out = out + (beam ** 2 * 10)[..., None] * (mean / max(1.0, mean.max()))
    seats = np.zeros((H, W), np.float32)                                                  # three rows of seat backs
    for row, (yy0, rh, n) in enumerate(((840, 120, 9), (930, 150, 7), (1010, 140, 5))):
        sw = W / n
        for i in range(n + 1):
            cx = (i + (0.5 if row % 2 else 0.0)) * sw
            cv2.ellipse(seats, (int(cx), int(yy0)), (int(sw * 0.42), int(rh * 0.5)), 0, 180, 360, 1.0, -1, cv2.LINE_AA)
        cv2.rectangle(seats, (0, int(yy0)), (W, H), 1.0, -1)
    seats = cv2.GaussianBlur(seats, (0, 0), 3)[..., None]
    out = out * (1 - seats) + seats * 4
    from visual6 import optics as OPT
    return OPT.vignette(np.clip(out, 0, 255).astype(np.uint8), 0.6, 3.0)


def grade_toward(render, photo, amount=0.7):
    """render-becomes-evidence: pull the render's per-channel mean/std toward the photo's (faded print, blacks ~10),
    so the luma shift at the dissolve stays < 15 L (y09 00:27). Only the RENDER moves; the photo is never regraded."""
    r = render.astype(np.float32)
    p = cv2.resize(photo, (r.shape[1], r.shape[0])).astype(np.float32)
    mr, sr = r.mean((0, 1)), r.std((0, 1)) + 1e-3
    mp, sp = p.mean((0, 1)), p.std((0, 1)) + 1e-3
    g = (r - mr) / sr * sp + mp
    g = np.maximum(g, 10)                                                                   # lifted blacks
    return np.clip(r * (1 - amount) + g * amount, 0, 255).astype(np.uint8)


def match_dissolve(render, photo, t, start, frames=8, fps=30):
    """the render graded toward the photo, then an 8 f linear dissolve into the photo at `start`"""
    k = min(1.0, max(0.0, (t - start) * fps / frames))
    g = grade_toward(render, photo, min(1.0, 0.35 + k))
    p = cv2.resize(photo, (render.shape[1], render.shape[0]))
    return np.clip(g * (1 - k) + p * k, 0, 255).astype(np.uint8)


def push_through(photo, nxt, t, fps=30):
    """photo -> world: a 6 f push into the pinned photo, then a 2 f dissolve to the live shot (y10 00:38.0-00:38.7)"""
    f = t * fps
    k = 1 + 0.35 * min(1.0, f / 6) ** 2
    M = np.float32([[k, 0, (1 - k) * photo.shape[1] / 2], [0, k, (1 - k) * photo.shape[0] / 2]])
    a = cv2.warpAffine(photo, M, (photo.shape[1], photo.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    d = min(1.0, max(0.0, (f - 6) / 2))
    b = cv2.resize(nxt, (a.shape[1], a.shape[0]))
    return np.clip(a * (1 - d) + b * d, 0, 255).astype(np.uint8)


def reticle_carry(frame_a, frame_b, t, center=(960, 540), dur=1.3):
    """the map's route-end ellipse stays screen-locked while the map dissolves into the next shot (y03 00:58.5)"""
    k = min(1.0, max(0.0, t / dur))
    out = np.clip(frame_a * (1 - k) + cv2.resize(frame_b, (frame_a.shape[1], frame_a.shape[0])) * k, 0, 255).astype(np.uint8)
    rx, ry = int(150 - 40 * k), int(62 + 50 * k)                                           # ellipse -> round reticle
    cv2.ellipse(out, center, (rx, ry), 0, 0, 360, (255, 255, 255), 3, cv2.LINE_AA)
    for a in (0, 90, 180, 270):
        dx, dy = math.cos(math.radians(a)), math.sin(math.radians(a))
        cv2.line(out, (int(center[0] + dx * (rx + 10)), int(center[1] + dy * (ry + 10))),
                 (int(center[0] + dx * (rx + 34)), int(center[1] + dy * (ry + 34))), (255, 255, 255), 2, cv2.LINE_AA)
    return out


def disclosure(frame, text="Visual reconstruction. Details may vary.", t=1.0):
    """the reconstruction tag: top-right, ~13 px cap @1080, 75 % white (y03 03:26)"""
    from PIL import Image, ImageDraw, ImageFont
    from visual6 import FRONTIER
    im = Image.fromarray(frame).convert("RGBA")
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    s = frame.shape[0] / 1080
    f = ImageFont.truetype(str(FRONTIER / "assets" / "fonts" / "Inter-SemiBold.ttf"), int(19 * s))
    ImageDraw.Draw(lay).text((im.width - int(60 * s), int(52 * s)), text, font=f, anchor="ra",
                             fill=(255, 255, 255, int(190 * min(1.0, t / 0.4))))
    return np.asarray(Image.alpha_composite(im, lay).convert("RGB"))
