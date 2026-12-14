"""intros/whois/props.py — the generated pieces of a WHO IS intro: photo windows, the desktop wallpaper, the search page states.

    python3 -m intros.whois.props windows SPEC.json      # 3 photo windows (RGBA, shadow included) -> build/win_{0,1,2}.png
    python3 -m intros.whois.props wallpaper OUT.png       # abstract wave desktop (no Apple art)
    python3 -m intros.whois.props search SPEC.json        # search page states -> build/search_<k>.png + search.json (Chromium, run under gpurun)

SPEC.json: {"build": dir, "name": "Kim Yo Jong", "joke": " kardashian married to", "first": "Kim",
            "photos": [{"file": .., "crop": [x0, y0, x1, y1]}, x3]}
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent


# ── photo windows ───────────────────────────────────────────────────────────────────────────────
def window(photo: Image.Image, pw: int = 1200, ss: int = 2) -> Image.Image:
    """A dark photo-viewer window around a portrait photo, drawn at ss× and brought down (anti-aliased).
    pw = the photo's width in output px; the window keeps the photo's aspect. Returns RGBA with a soft shadow."""
    ph = int(round(pw * photo.height / photo.width))
    bar = int(round(pw * 0.085))                       # toolbar height (ref: ~40 px on a 470 px window)
    pad = int(round(pw * 0.10))                        # room for the shadow
    W, H = pw + 2 * pad, ph + bar + 2 * pad
    S = ss
    img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    # shadow
    sh = Image.new("L", (W * S, H * S), 0)
    ImageDraw.Draw(sh).rounded_rectangle([pad * S, (pad + bar * 0.4) * S, (pad + pw) * S, (pad + bar + ph + bar * 0.5) * S],
                                         radius=int(pw * 0.02 * S), fill=200)
    sh = sh.filter(ImageFilter.GaussianBlur(pw * 0.045 * S))
    shadow = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    shadow.putalpha(sh)
    img = Image.alpha_composite(img, shadow)
    d = ImageDraw.Draw(img)
    r = int(pw * 0.022 * S)
    x0, y0, x1, y1 = pad * S, pad * S, (pad + pw) * S, (pad + bar + ph) * S
    d.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=(30, 30, 32, 255), outline=(70, 70, 74, 255), width=max(1, S))
    # toolbar: traffic lights + grey glyphs
    cy = y0 + bar * S / 2
    lr = pw * 0.0125 * S
    for k, col in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
        cx = x0 + pw * 0.035 * S + k * pw * 0.034 * S
        d.ellipse([cx - lr, cy - lr, cx + lr, cy + lr], fill=col + (255,))
    g = (150, 150, 155, 255)
    u = pw * 0.012 * S
    def box(cx, w=1.6, h=1.2):
        d.rounded_rectangle([cx - w * u, cy - h * u, cx + w * u, cy + h * u], radius=int(0.3 * u), outline=g, width=max(1, int(0.22 * u)))
    def circ(cx, rr=1.1):
        d.ellipse([cx - rr * u, cy - rr * u, cx + rr * u, cy + rr * u], outline=g, width=max(1, int(0.22 * u)))
    gx = x0 + pw * 0.15 * S
    box(gx); d.line([gx - 0.6 * u, cy - 1.2 * u, gx - 0.6 * u, cy + 1.2 * u], fill=g, width=max(1, int(0.22 * u)))
    for k, fn in enumerate([circ, circ, circ, box, box, circ]):
        fn(x0 + pw * (0.30 + k * 0.085) * S)
    d.line([x0 + pw * 0.22 * S, cy - 1.0 * u, x0 + pw * 0.22 * S, cy + 1.0 * u], fill=(90, 90, 95, 255), width=max(1, int(0.15 * u)))
    # the photo (bottom corners rounded)
    pimg = photo.convert("RGB").resize((pw * S, ph * S), Image.LANCZOS)
    m = Image.new("L", (pw * S, ph * S), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, -r * 2, pw * S - 1, ph * S - 1], radius=r, fill=255)
    img.paste(pimg, (x0, y0 + bar * S), m)
    # hairline under the toolbar
    d.line([x0, y0 + bar * S, x1, y0 + bar * S], fill=(10, 10, 12, 255), width=max(1, S))
    out = img.resize((W, H), Image.LANCZOS)
    meta = {"pad": pad, "bar": bar, "pw": pw, "ph": ph, "W": W, "H": H}
    return out, meta


def windows(spec: dict) -> list:
    build = Path(spec["build"]); build.mkdir(parents=True, exist_ok=True)
    metas = []
    for k, p in enumerate(spec["photos"]):
        im = Image.open(p["file"]).convert("RGB")
        if p.get("crop"):
            im = im.crop(tuple(p["crop"]))
        im.save(build / f"photo_{k}.jpg", quality=95)
        w, meta = window(im, pw=int(p.get("pw", 1200)))
        w.save(build / f"win_{k}.png")
        meta["file"] = str(build / f"win_{k}.png")
        meta["photo"] = str(build / f"photo_{k}.jpg")
        metas.append(meta)
    (build / "windows.json").write_text(json.dumps(metas, indent=1))
    return metas


# ── wallpaper ───────────────────────────────────────────────────────────────────────────────────
def wallpaper(out: Path, W: int = 3200, H: int = 1800, seed: int = 7) -> None:
    """A modern-desktop look drawn from scratch: a magenta → crimson field on the left, and on the right broad colour
    bands (blue, cyan, white, amber, yellow, orange, red) lying almost flat and drooping as they flow left."""
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    u, v = x / W, y / H
    def lerp(a, b, t):
        return a + (b - a) * t[..., None]
    c = lambda h: np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.float32) / 255
    img = lerp(c("#6a1b9a"), c("#d81b60"), np.clip(u * 1.2 + v * 0.25, 0, 1))
    img = lerp(img, c("#e53935"), np.clip((u - 0.2) * 1.6 + (v - 0.5) * 0.6, 0, 1) * 0.55)
    # the band stack: boundaries y_k(u) = y0_k + droop·(1-u)^2 + a gentle wave; band k fills [y_{k-1}, y_k)
    stack = [("#0d47a1", "#1976d2", 0.10), ("#29b6f6", "#81d4fa", 0.21), ("#eef3f8", "#ffffff", 0.31),
             ("#ff8f00", "#ffa726", 0.43), ("#ffca28", "#ffe082", 0.53), ("#ff5722", "#ff7043", 0.66),
             ("#e0103e", "#e53935", 0.80)]
    droop = 0.95
    wave = 0.025 * np.sin(u * math.pi * 2.2 + 0.6)
    # the bands only exist right of a soft curved edge; each band starts where the one above ends (no seams)
    edge = np.clip((u - (0.36 + 0.34 * v ** 1.3)) / 0.025, 0, 1)
    bands = None
    prev = None
    for k, (lo, hi, y0) in enumerate(stack):
        yk = y0 + droop * (1 - u) ** 2 * (0.6 + 0.4 * v) + wave
        top = prev if prev is not None else np.full_like(u, -0.2)
        t = np.clip((v - top) / np.maximum(yk - top, 1e-3), 0, 1)
        col = lerp(c(lo), c(hi), 1 - t) * (0.88 + 0.12 * u)[..., None]
        if bands is None:
            bands = col
        else:
            w = np.clip((v - top) / 0.003, 0, 1)[..., None]
            bands = bands * (1 - w) + col * w
        prev = yk
    below = np.clip((v - prev) / 0.003, 0, 1)[..., None]      # under the last band: the red field again
    m = edge[..., None] * (1 - below)
    img = img * (1 - m) + bands * m
    # soft light from the top right, a little shade bottom left
    img = img * (0.92 + 0.12 * np.clip(u - v * 0.3, 0, 1))[..., None]
    img = np.clip(img, 0, 1)
    pil = Image.fromarray((img * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(4))
    pil.save(out, quality=95)


# ── search page states (Chromium) ───────────────────────────────────────────────────────────────
def search_states(spec: dict) -> list:
    """The states of the search page typed in the intro — returns [{t0, file, ...}] and writes PNGs (DSF 3)."""
    name, first, joke = spec["name"], spec.get("first") or spec["name"].split()[0], spec.get("joke", "")
    nm = name
    # typed: "Who is " then the first name letter by letter, the joke completion, then on to the full name
    q0 = "Who is"
    st = []
    def sugg_main(q):
        return [{"t": q, "g": "Search"}]
    filler = [{"t": "who is the richest man in the world"}, {"t": "who is the president of the united states"}]
    st.append({"key": "s0a", "q": q0, "cursor": True, "sugg": sugg_main(q0) + filler, "hl": 0})
    st.append({"key": "s0b", "q": q0, "cursor": False, "sugg": sugg_main(q0) + filler, "hl": 0})
    # the first word typed in at most four steps (the reference: one letter per 0.08 s)
    steps = min(4, len(first))
    cuts = sorted({max(1, round(len(first) * (i + 1) / steps)) for i in range(steps)})
    for k, n in enumerate(cuts, 1):
        q = f"{q0} {first[:n]}"
        st.append({"key": f"t{k}", "q": q, "cursor": True, "sugg": sugg_main(q) + filler, "hl": 0})
    if joke:
        q = f"{q0} {first}"
        st.append({"key": "joke", "q": q, "sel": joke, "sugg": [{"t": f"who is {first.lower()}{joke}", "b": joke.strip(), "g": "Search"},
                                                                {"t": f"Who is {first}"}, {"t": f"who is {first.lower()} {nm.split()[-1].lower()}"}], "hl": 0})
    rest = nm[len(first):]
    nxt = f"{q0} {first}{rest[:2]}"
    st.append({"key": "next", "q": nxt, "cursor": True, "sugg": [{"t": nxt, "g": "Search"}, {"t": f"who is {first.lower()}{joke}"},
                                                              {"t": f"who is {nm.lower()}"}], "hl": 0})
    # punch-in state: nearly the whole name typed, the last letters offered by autocomplete, the row picked
    cut = max(2, min(3, len(nm.split()[-1]) - 1))
    st.append({"key": "punch", "card": True, "q": f"{q0} {nm[:-cut]}", "sel": nm[-cut:],
               "sugg": [{"t": f"who is {nm.lower()}", "g": "Search"}, {"t": f"Who is {nm[:-cut]}"}], "hl": 0, "bar": True,
               "ptr": [640, 405]})
    # drawn with PIL (searchpage.py): no browser, so a render never waits for the machine's browser slot
    from . import searchpage
    build = Path(spec["build"]); build.mkdir(parents=True, exist_ok=True)
    out = []
    for s in st:
        im, geo = searchpage.render(s)
        f = build / f"search_{s['key']}.png"
        im.save(f)
        out.append(dict(s, file=str(f), geo=geo))
    (build / "search.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "windows":
        print(json.dumps(windows(json.loads(Path(sys.argv[2]).read_text())), indent=1))
    elif cmd == "wallpaper":
        wallpaper(Path(sys.argv[2]))
    elif cmd == "search":
        r = search_states(json.loads(Path(sys.argv[2]).read_text()))
        print(len(r), "states")
