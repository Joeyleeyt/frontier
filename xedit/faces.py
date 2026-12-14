"""XFACES — living photos and face masks for XCOMP (learned from thevfxcobra r12 + r15, 2026-10-15).

A still of a person becomes a LIVING PHOTO: the cut-out is put on a flat key colour where it will sit on screen, an
image-to-video model (Kling 3.0 via shorts_shots) makes it breathe, blink, smile and tilt its head, and the worker
(faces_worker.py, in the MediaPipe venv) keys it back to an alpha video, paints face masks that move WITH the face
(the clown verdict, revealed by a top→bottom wipe per face), adds a glint, and writes a WebM VP9 with alpha that the
XCOMP `video` layer plays (skills_faces.js: living_subject).

    from xedit import faces
    clip = faces.living_clip(photo, out_dir, seconds=8, paint={"preset": "clown", "t0": 4.65}, glint={"t0": 6.6})
    → {"webm", "json", "info": {...}, "plate": [W, H], "placement": {...}, "usd"}

CLI:  python3 -m xedit.faces living PHOTO OUT_DIR [--seconds 8] [--paint 4.65] [--glint 6.6] [--engine kie_kling3_pro]
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

FR = Path(__file__).resolve().parent.parent
if str(FR) not in sys.path:
    sys.path.insert(0, str(FR))

VENV_PY = Path(os.environ.get("XFACES_PY", str(Path.home() / "frontier_refs/xfaces/.venv/bin/python")))
WORKER = Path(__file__).resolve().parent / "faces_worker.py"
KEY = (0, 177, 64)                    # chroma green: far from skin, hair and most clothes
W, H = 1920, 1080

LIVING_PROMPT = ("The photo comes alive with small, natural, realistic motion: {who} breathes, blinks, smiles and "
                 "slightly tilts and turns the head a little left and right, the eyes glance around and come back to "
                 "the camera. Same pose and position the whole time. Static locked-off camera, no zoom, no pan, no "
                 "cut. The background is a perfectly flat, uniform chroma-green screen that never changes.")


def _env():
    try:
        from dotenv import load_dotenv
        load_dotenv(FR / ".env")
    except Exception:                                            # noqa: BLE001 - the keys may already be set
        pass


def _sha(*parts) -> str:
    h = hashlib.sha1()
    for p in parts:
        if isinstance(p, Path) and p.is_file():
            h.update(p.read_bytes())
        else:
            h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]


def cutout(photo, cache_dir) -> Path:
    """RGBA cut-out of the photo (an RGBA input is used as it is)."""
    from PIL import Image
    photo = Path(photo)
    im = Image.open(photo)
    if im.mode == "RGBA" and im.getchannel("A").getextrema()[0] < 250:
        return photo
    _env()
    import photofx
    return Path(photofx.cutout(photo, Path(cache_dir), log=print))


def face_box(rgba_path):
    """The biggest face {box: [x, y, w, h], lm} in fractions of the cut-out (YuNet, cached by xcomp)."""
    from xedit import xcomp
    return xcomp.face_info(Path(rgba_path))


def make_plate(cut, out_dir, face_h=0.21, face_c=(0.5, 0.30), key=KEY, size=(W, H)):
    """The cut-out on the key colour, scaled so its face is face_h of the frame high and centred on face_c.
    Writes plate.jpg (what the video model sees) + plate_alpha.png (the silhouette there). Returns the placement."""
    from PIL import Image
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    im = Image.open(cut).convert("RGBA")
    fb = face_box(cut)
    if not fb:
        raise RuntimeError(f"no face found in {cut}")
    bx, by, bw, bh = fb["box"]
    fw_px, fh_px = bw * im.width, bh * im.height
    s = face_h * size[1] / fh_px
    nw, nh = max(1, int(round(im.width * s))), max(1, int(round(im.height * s)))
    sm = im.resize((nw, nh), Image.LANCZOS)
    fcx, fcy = (bx + bw / 2) * nw, (by + bh / 2) * nh
    ox, oy = int(round(face_c[0] * size[0] - fcx)), int(round(face_c[1] * size[1] - fcy))
    plate = Image.new("RGBA", size, tuple(key) + (255,))
    plate.alpha_composite(sm, (ox, oy)) if ox >= 0 and oy >= 0 else plate.paste(sm, (ox, oy), sm)
    alpha = Image.new("L", size, 0)
    alpha.paste(sm.getchannel("A"), (ox, oy))
    pj, pa = out_dir / "plate.jpg", out_dir / "plate_alpha.png"
    plate.convert("RGB").save(pj, "JPEG", quality=95)
    alpha.save(pa)
    place = {"scale": s, "offset": [ox, oy], "size": [nw, nh], "face_h": face_h, "face_c": list(face_c),
             "face_px": [round(fw_px * s, 1), round(fh_px * s, 1)]}
    (out_dir / "plate.json").write_text(json.dumps(place, indent=1))
    return pj, pa, place


def animate(plate, dest, prompt, seconds=8, engine="kie_kling3_pro", log=print) -> dict:
    """The living clip (paid, cached: the same plate + prompt + engine + length is never paid twice)."""
    dest = Path(dest)
    meta = dest.with_suffix(".meta.json")
    key = _sha(plate, prompt, engine, seconds)
    if dest.exists() and meta.exists():
        m = json.loads(meta.read_text())
        if m.get("key") == key:
            log(f"  faces: living clip cached ({dest.name})")
            return m
    _env()
    import shorts_shots as ss
    got = ss._i2v_call(engine, Path(plate), prompt, float(seconds), dest, dest.parent, log, f"living photo {dest.stem}")
    m = {"key": key, "engine": engine, "seconds": seconds, "prompt": prompt, "usd": got.get("usd"),
         "measured": got.get("measured")}
    meta.write_text(json.dumps(m, indent=1))
    return m


def bake(src_mp4, still_alpha, out_webm, *, fps=30, seconds=None, paint=None, glint=None, grade=None, key=KEY,
         preview=None, crf=22, motion_px=None, erase=None, rim=None, log=print) -> dict:
    """Key + mask + glint → WebM with alpha (faces_worker.py in the MediaPipe venv). Returns the clip info."""
    out_webm = Path(out_webm)
    job = {"src": str(src_mp4), "still_alpha": str(still_alpha), "out": str(out_webm), "fps": fps, "key": list(key),
           "paint": paint, "glint": glint, "grade": grade, "crf": crf, "preview": preview or []}
    if seconds:
        job["seconds"] = seconds
    if motion_px:
        job["motion_px"] = motion_px
    if erase:
        job["erase"] = erase
    if rim:
        job["rim"] = rim
    jf = out_webm.with_suffix(".job.json")
    jf.write_text(json.dumps(job, indent=1))
    if not VENV_PY.exists():
        raise RuntimeError(f"faces: the MediaPipe venv is missing ({VENV_PY}); "
                           f"python3.12 -m venv … && pip install mediapipe opencv-python-headless numpy")
    r = subprocess.run([str(VENV_PY), str(WORKER), "bake", str(jf)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"faces worker failed: {r.stderr[-1500:]}")
    log("  faces: " + r.stdout.strip().splitlines()[-1])
    return json.loads(Path(str(out_webm) + ".json").read_text())


# public roles a face mask may be painted on (heads.PUBLIC_KINDS + the business / creator figures of commentary videos)
MASK_KINDS = {"head_of_state", "dictator", "politician", "official", "historical_figure", "military_leader",
              "executive", "founder", "ceo", "businessperson", "celebrity", "influencer", "creator"}


def mask_allowed(person: str, verdict: str, kind: str) -> tuple:
    """A face mask is a symbolic verdict — opt-in like heads.allowed: a NAMED public figure (MASK_KINDS) and a documented
    verdict from the fact sheet (a conviction, a ruling, a public collapse — not an accusation). Returns (ok, why)."""
    if not person or not person.strip():
        return False, "no person named"
    if (kind or "").lower() not in MASK_KINDS:
        return False, f"{person}: '{kind}' is not a public role ({', '.join(sorted(MASK_KINDS))}) — no mask"
    if not verdict or len(verdict.strip()) < 12:
        return False, f"{person}: no documented verdict behind the mask — no mask"
    return True, f"{person} ({kind}): {verdict.strip()[:120]}"


def living_clip(photo, out_dir, *, seconds=8, who="the person", prompt=None, engine="kie_kling3_pro", face_h=0.21,
                face_c=(0.5, 0.30), paint=None, glint=None, grade=None, fps=30, cut_seconds=None, preview=None,
                erase=None, rim=None, name="living", log=print) -> dict:
    """photo → cut-out → plate → AI living clip → keyed, masked WebM. Everything cached in out_dir."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if paint and paint.get("person") is not None:             # the director passes the facts → the opt-in rule decides
        ok, why = mask_allowed(paint.get("person"), paint.get("verdict", ""), paint.get("kind", ""))
        log(f"  faces: mask {'allowed' if ok else 'REFUSED'} — {why}")
        paint = {k: v for k, v in paint.items() if k not in ("person", "verdict", "kind")} if ok else None
    cut = cutout(photo, out_dir / "_cut")
    pj, pa, place = make_plate(cut, out_dir, face_h, face_c)
    pr = prompt or LIVING_PROMPT.format(who=who)
    m = animate(pj, out_dir / f"{name}_src.mp4", pr, seconds, engine, log)
    info = bake(out_dir / f"{name}_src.mp4", pa, out_dir / f"{name}.webm", fps=fps, seconds=cut_seconds, paint=paint,
                glint=glint, grade=grade, preview=preview, erase=erase, rim=rim, log=log)
    return {"webm": str(out_dir / f"{name}.webm"), "json": str(out_dir / f"{name}.webm.json"), "info": info,
            "plate": [W, H], "placement": place, "usd": m.get("usd"), "cut": str(cut)}


def guard_cutout_edges(spec: dict, base=None, log=print) -> list:
    """A cut-out whose alpha reaches the photo's own border (a body cropped by the original frame) shows a hard straight
    line the moment that border enters the frame — Robin 2026-10-15: "to se nesmí stávat … nikdy". Every such picture
    gets a soft edge fade on the touching sides (bottom 0.12, sides 0.08) unless the spec set one. Returns the ids."""
    from PIL import Image
    base = Path(base or ".")
    fixed = []
    for iid, ref in (spec.get("images") or {}).items():
        r = ref if isinstance(ref, dict) else {"src": ref}
        if not isinstance(r.get("src"), str) or r["src"].startswith("data:"):
            continue
        path = Path(os.path.expanduser(r["src"]))
        path = path if path.is_absolute() else base / path
        try:
            im = Image.open(path)
            if im.mode != "RGBA":
                continue
            bb = im.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()
        except Exception:                                            # noqa: BLE001 - a picture we cannot read is not ours to fix
            continue
        if not bb:
            continue
        w, h = im.size
        touch = {"bottom": bb[3] >= h - 2, "left": bb[0] <= 1, "right": bb[2] >= w - 1, "top": bb[1] <= 1}
        fade = dict(r.get("fade") or {})
        need = {k: (0.12 if k == "bottom" else 0.08) for k, v in touch.items() if v and k not in fade}
        if need:
            fade.update(need)
            r = dict(r, fade=fade)
            spec["images"][iid] = r
            fixed.append(iid)
            log(f"  faces: {iid} is cut by its photo's {', '.join(need)} edge → soft fade {need}")
    return fixed


def prepare_spec(spec: dict, work_dir, log=print) -> dict:
    """The director writes living_subject nodes with a PHOTO instead of a prepared video:
        {"skill": "living_subject", "t": 14.6, "until": 23.0, "photo": "holmes.jpg", "who": "the woman",
         "mask": {"preset": "clown", "t": 20.5, "person": "Elizabeth Holmes", "kind": "founder",
                  "verdict": "Convicted 3 Jan 2022 of defrauding investors"}, "glint_t": 21.95,
         "face_h": 0.21, "face_c": [0.5, 0.30]}
    → makes the living clip (paid once, cached in work_dir), paints the mask only when mask_allowed() says so,
    embeds the WebM in spec["videos"] and fills video/crop/plate on the node. Returns the spec (changed in place)."""
    work_dir = Path(work_dir)
    guard_cutout_edges(spec, spec.get("_base"), log=log)
    vids = spec.setdefault("videos", {})
    for i, node in enumerate(spec.get("timeline") or []):
        if node.get("skill") != "living_subject" or not node.get("photo") or node.get("video") in vids:
            continue
        t0 = float(node.get("t", 0))
        length = float(node.get("until", t0 + 8)) - t0
        seconds = max(3, min(15, int(round(length + 0.49))))
        m = node.get("mask") or None
        paint = None
        if m:
            paint = {"preset": m.get("preset", "clown"), "t0": float(m["t"]) - t0, "dur": float(m.get("dur", 0.18)),
                     "stagger": float(m.get("stagger", 0.035)), "person": m.get("person", ""), "kind": m.get("kind", ""),
                     "verdict": m.get("verdict", "")}
        glint = {"t0": float(node["glint_t"]) - t0} if node.get("glint_t") is not None else None
        name = node.get("id") or f"live{i}"
        clip = living_clip(node["photo"], work_dir / name, seconds=seconds, who=node.get("who", "the person"),
                           face_h=float(node.get("face_h", 0.21)), face_c=tuple(node.get("face_c", (0.5, 0.30))),
                           paint=paint, glint=glint, grade=node.get("grade"), rim=node.get("rim"),
                           erase=node.get("erase"), log=log)
        vid = f"{name}_video"
        vids[vid] = video_uri(clip["webm"])
        node.update(video=vid, crop=clip["info"]["crop"], plate=clip["info"]["plate"])
        log(f"  faces: {name} — {seconds} s living clip (${clip.get('usd') or 0:.2f}), mask "
            f"{'on' if clip['info'].get('paint') else 'off'}")
    return spec


def render(spec, out, work_dir=None, log=print):
    """prepare_spec + xcomp.render (packs get 'faces' added)."""
    from xedit import xcomp
    sp = json.loads(Path(spec).read_text()) if isinstance(spec, (str, Path)) else dict(spec)
    packs = sp.setdefault("packs", [])
    if packs and "faces" not in packs:
        packs.append("faces")
    prepare_spec(sp, Path(work_dir or Path(out).with_suffix("")).expanduser(), log=log)
    return xcomp.render(sp, out, base=Path(spec).parent if isinstance(spec, (str, Path)) else None)


def video_uri(webm) -> str:
    import base64
    return "data:video/webm;base64," + base64.b64encode(Path(webm).read_bytes()).decode()


def _cli(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="xedit.faces")
    sub = ap.add_subparsers(dest="cmd")
    a = sub.add_parser("living")
    a.add_argument("photo")
    a.add_argument("out_dir")
    a.add_argument("--seconds", type=float, default=8)
    a.add_argument("--who", default="the person")
    a.add_argument("--engine", default="kie_kling3_pro")
    a.add_argument("--paint", type=float, default=None, help="clown reveal start (s from the clip start)")
    a.add_argument("--glint", type=float, default=None)
    a.add_argument("--face-h", type=float, default=0.21)
    a.add_argument("--face-c", type=float, nargs=2, default=(0.5, 0.30))
    a.add_argument("--preview", type=float, nargs="*", default=None)
    b = sub.add_parser("rebake")
    b.add_argument("out_dir")
    b.add_argument("--paint", type=float, default=None)
    b.add_argument("--glint", type=float, default=None)
    b.add_argument("--preview", type=float, nargs="*", default=None)
    b.add_argument("--name", default="living")
    args = ap.parse_args(argv)
    if args.cmd == "living":
        r = living_clip(args.photo, args.out_dir, seconds=args.seconds, who=args.who, engine=args.engine,
                        face_h=args.face_h, face_c=tuple(args.face_c),
                        paint={"preset": "clown", "t0": args.paint} if args.paint is not None else None,
                        glint={"t0": args.glint} if args.glint is not None else None, preview=args.preview)
        print(json.dumps({k: r[k] for k in ("webm", "usd")} | {"crop": r["info"]["crop"], "faces": r["info"]["faces"]}))
        return 0
    if args.cmd == "rebake":
        d = Path(args.out_dir)
        er = json.loads((d / "erase.json").read_text()) if (d / "erase.json").exists() else None
        look = json.loads((d / "look.json").read_text()) if (d / "look.json").exists() else {}
        info = bake(d / f"{args.name}_src.mp4", d / "plate_alpha.png", d / f"{args.name}.webm", erase=er, grade=look.get("grade"), rim=look.get("rim"),
                    paint={"preset": "clown", "t0": args.paint} if args.paint is not None else None,
                    glint={"t0": args.glint} if args.glint is not None else None, preview=args.preview)
        print(json.dumps({k: info[k] for k in ("webm", "frames", "crop", "faces")}))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
