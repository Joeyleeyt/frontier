"""Example kits of library builder 4's families (dossier · gallery · meta · casefile · faces · heads), copied DOWN-SIZED from the
finished replicas (frontier_refs/xedit/replicas/*, sam15) into library/assets/<family>/ — the templates' `example` slots point
here. Real photos / documents only for people and records (licences in library/assets/CREDITS.md); AI pictures only as neutral
plates and props (no people, no text). Re-run: python3 xedit/library/_src/lib2_assets.py [family …]
"""
import sys
from pathlib import Path

from PIL import Image

LIB = Path(__file__).resolve().parent.parent
A = LIB / "assets"
R = Path.home() / "frontier_refs" / "xedit" / "replicas"
S15 = Path.home() / "frontier_refs" / "xedit" / "sam15" / "replica" / "assets"


def put(src: Path, dst: Path, max_px: int, mode: str = None, quality: int = 88, bg=(214, 210, 200)):
    """down-size (longest side ≤ max_px); RGBA stays PNG, everything else JPEG; an RGBA page can be flattened on `bg`."""
    if dst.exists():
        return dst
    im = Image.open(src)
    im.load()
    if mode == "flatten" and im.mode in ("RGBA", "LA"):
        base = Image.new("RGB", im.size, bg)
        base.paste(im.convert("RGBA"), mask=im.convert("RGBA").getchannel("A"))
        im = base
    if max(im.size) > max_px:
        s = max_px / max(im.size)
        im = im.resize((max(2, round(im.width * s)), max(2, round(im.height * s))), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.suffix.lower() == ".png":
        im.save(dst, "PNG", optimize=True)
    else:
        im.convert("RGB").save(dst, "JPEG", quality=quality)
    print(f"  {dst.relative_to(LIB)} {im.size}")
    return dst


def dossier():
    d = A / "dossier"
    r4, r5 = R / "r04_sikorski" / "assets", R / "r05_wallenberg" / "assets"
    put(r4 / "src/Wladyslaw_Sikorski_2.jpg", d / "sikorski_portrait.jpg", 1500)
    put(r4 / "src/Sikorski_in_Gibraltar.jpg", d / "sikorski_gibraltar.jpg", 1300)
    put(r4 / "cut/kurier.png", d / "kurier_polski_1943.jpg", 1800, mode="flatten")
    put(r4 / "cut/pdw_clip.jpg", d / "pdw_obituary_1943.jpg", 900)
    put(r4 / "src/Katastrofa_lotnicza_samolotu_C-87_02.jpg", d / "crash_site_1943.jpg", 1300)
    put(r5 / "cut/passport.jpg", d / "wallenberg_passport.jpg", 1400)
    put(r5 / "cut/queue.jpg", d / "budapest_1944_queue.jpg", 1100)
    put(r5 / "cut/lubyanka.jpg", d / "lubyanka_1961.jpg", 1100)
    put(r5 / "cut/schutzpass.jpg", d / "schutzpass_1944.jpg", 1300)
    put(r5 / "cut/tank.jpg", d / "budapest_1944_tank.jpg", 1200)
    put(r5 / "cut/portrait.jpg", d / "wallenberg_portrait.jpg", 1300)
    put(r5 / "cut/map.png", d / "map_europe_dark.jpg", 2200, quality=90)
    k = d / "kit"                                                  # neutral AI plate + props (no people, no text) + the procedural mat
    put(r5 / "cut/desk.jpg", k / "desk_walnut.jpg", 2600)
    put(r5 / "cut/mat.png", k / "cutting_mat.png", 900)
    put(r5 / "cut/pen.png", k / "pen.png", 520)
    put(r5 / "cut/glasses.png", k / "glasses.png", 640)
    put(r5 / "cut/stamp.png", k / "stamp.png", 480)


def gallery():
    d = A / "gallery"
    r1 = R / "r01_bombs" / "assets"
    for n, m in (("aerial.jpg", 2000), ("forest.jpg", 2200), ("ruins.jpg", 2200), ("sky.jpg", 2200), ("tower.jpg", 1800), ("wall.jpg", 1425)):
        put(r1 / "cut" / n, d / "kit" / n, m)
    for n, m in (("gate_open.png", 1300), ("pine.png", 900), ("bunker_hero.png", 1360), ("geiger.png", 700), ("gasmask.png", 700), ("cap.png", 700), ("crate.png", 700), ("wire.png", 900)):
        put(r1 / "cut" / n, d / "kit" / n, m)
    put(r1 / "cut/spychalski.jpg", d / "spychalski_1965.jpg", 1300)
    put(r1 / "cut/bunker_print.jpg", d / "bunker_3001.jpg", 1500)
    put(r1 / "cut/cia_p1.jpg", d / "cia_bulletin_1972.jpg", 1500)
    put(r1 / "cut/cia_map_page.jpg", d / "cia_map_1972.jpg", 1400)
    put(r1 / "cut/ramp.jpg", d / "borne_sulinowo_ramp.jpg", 1600)


def meta():
    d = A / "meta"
    for n, m in (("z1_cut.png", 1300), ("z2_cut.png", 1300), ("z3_cut.png", 1300)):
        put(S15 / n, d / f"zuckerberg_{n}", m)
    put(S15 / "z4_bg.jpg", d / "zuckerberg_stage.jpg", 1600)
    put(S15 / "ig_founders.jpg", d / "instagram_founders.jpg", 1600)
    put(S15 / "ig_founders_systrom.jpg", d / "systrom.jpg", 1100)
    put(S15 / "ig_founders_krieger.jpg", d / "krieger.jpg", 1100)
    put(S15 / "phone_back.jpg", d / "phone_back_photo.jpg", 1000)
    k = d / "kit"
    put(S15 / "bill_100_front.jpg", k / "bill_front.jpg", 900)
    put(S15 / "bill_100_back.jpg", k / "bill_back.jpg", 900)
    put(S15 / "phone_back_cut.png", k / "phone_back.png", 700)
    put(S15 / "cork.jpg", k / "cork.jpg", 1600)


def casefile():
    """r10: the blank manila folder front (the r10 manila + finger notch WITHOUT its print: the label is typed by the template), its
    back with loose-leaf sheets, the tape strip, the paint time map, the grey cloth plate, the generic desktop chrome (no logos)."""
    import numpy as np
    d = A / "casefile"
    k = d / "kit"
    r10 = R / "r10_depository" / "assets"
    for n, m in (("folder_back.png", 2080), ("tape.png", 520), ("paint_map.png", 1200), ("cloth.jpg", 2400), ("desk_back.jpg", 2600),
                 ("desk_player.png", 1555), ("desk_form1.png", 1393)):
        put(r10 / "cut" / n, k / n, m)
    front = k / "folder_front_blank.png"
    if not front.exists():
        sys.path.insert(0, str(R / "r10_depository" / "src"))
        import prep_r10 as P                                         # the r10 manila generator (procedural, no AI)
        S_ = 2
        W_, H_ = 960 * S_, 756 * S_
        f = P.manila(W_, H_, 5)
        al = np.ones((H_, W_), dtype=np.float32)
        yy, xx = np.mgrid[0:H_, 0:W_].astype(np.float32)
        al[((xx - W_ * 0.5) / (W_ * 0.065)) ** 2 + ((yy - 0) / (H_ * 0.075)) ** 2 < 1.0] = 0
        f[yy < 10 * S_] *= 0.9
        f *= (1 - 0.08 * np.clip(1 - yy / (H_ * 0.12), 0, 1))[..., None]
        edge = np.minimum.reduce([xx, W_ - 1 - xx, yy, H_ - 1 - yy])
        f *= (0.93 + 0.07 * np.clip(edge / (6 * S_), 0, 1))[..., None]
        im = Image.fromarray(np.dstack([np.clip(f, 0, 255), al * 255]).astype(np.uint8), "RGBA")
        im = im.resize((W_ // 2, H_ // 2), Image.LANCZOS)
        k.mkdir(parents=True, exist_ok=True)
        im.save(front, optimize=True)
        print(f"  {front.relative_to(LIB)} {im.size}")
    # example pictures: Highsmith's PD view of the Depository cropped like the r10 film (the sixth-floor corner window at u 0.426, v 0.64)
    ex = d / "depository_1963.jpg"
    if not ex.exists():
        im = Image.open(r10 / "src_hi" / "tsbd_highsmith_3840.jpg").convert("RGB")
        W_, H_ = im.size
        x0, x1 = 0.27 * W_, 0.96 * W_
        ch = (x1 - x0) / 1.6
        y0 = (1925 / 4892) * H_ - 0.64 * ch
        im = im.crop((int(x0), int(y0), int(x1), int(y0 + ch))).resize((1600, 1000), Image.LANCZOS)
        im.save(ex, quality=88)
        print(f"  {ex.relative_to(LIB)} {im.size}")
    put(r10 / "cut" / "desk_main.jpg", d / "lbj_oath_1963.jpg", 1552)


def faces():
    """r12 / r15 (XFACES, Theranos replica): the cut-outs of the card fan (PD official portraits), the subject (CC BY 2.0) and
    the AI night-city set (a neutral plate, no person, no text)."""
    d = A / "faces"
    th = Path.home() / "frontier_refs" / "xfaces" / "replicas" / "theranos" / "assets"
    put(th / "cut/holmes_tc.png", d / "holmes_2014.png", 1500)
    for n in ("kissinger", "shultz", "mattis"):
        put(th / "cut" / f"{n}.png", d / f"{n}.png", 1000)
    put(th / "set_night.jpg", d / "set_night.jpg", 2200)


FAM = {"dossier": dossier, "gallery": gallery, "meta": meta, "casefile": casefile, "faces": faces}

if __name__ == "__main__":
    for f in (sys.argv[1:] or list(FAM)):
        print(f)
        FAM[f]()
