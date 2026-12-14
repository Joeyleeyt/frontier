"""lumen.py — LUMEN, the 2D style (engine v6, bible ~/frontier_refs/bibles/STYLE_2D.md). A visuals plugin like FOLIO,
but TEMPLATE-FIRST: a beat plan of parametric device templates (assets/lumen/) on Frontier's word clock, rendered
by headless Chromium on the CPU. styles/lumen.json -> look.visuals = "lumen" -> make_video._visuals_plugin.

  prepare(engine, script, job, style, force)   genome + director plan (lumen_plan.py), in parallel with the voice
  assemble(engine, job, mp3, srt, style, force, burn_subs)   plan -> timeline -> render -> sound -> _final_mux

CLI (run from the Frontier folder; wrap renders in gpurun on Robin's Mac and set LUMEN_HELD_LOCK=1):
  python lumen.py film JOB [--plan P] [--force]   JOB has audio.mp3 + words_heard.json (+ lumen_plan.json)
  python lumen.py stills JOB --at 1.0,5.5 [--scene 1]
  python lumen.py check                         renders every device once, reports JS errors (like kits.py check)
  python lumen.py fonts                         CZ/PL/DE glyph test of the bundled faces
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import lumen_genome  # noqa: E402
import lumen_render  # noqa: E402
import lumen_timeline  # noqa: E402

GLYPHS = "ěščřžýáíéúůďťňĚŠČŘŽÝÁÍÉÚŮĎŤŇąćęłńóśźżĄĆĘŁŃÓŚŹŻäöüßẞÄÖÜ„“”–—…°%’"


def _log(engine, msg):
    (engine.log if engine is not None and hasattr(engine, "log") else print)(msg)


# ── geo: lon/lat in a plan -> world px (D47 flat map, D44 trail) ─────────────────────────────────────────────
def geo_hook(sc: dict, body: dict) -> None:
    geo = sc.get("geo")
    if not geo:
        return
    import lumen_geo
    proj = lumen_geo.Proj(geo["box"], geo.get("width", 2100), geo.get("cx", 960), geo.get("cy", 540))
    for l in body["layers"]:
        p = l.setdefault("p", {})
        if l["d"] == "map":
            p["shapes"] = lumen_geo.shapes(geo["box"], geo.get("classes"), geo.get("level", "mid"), proj)
        if "ll" in p:
            p["x"], p["y"] = proj(*p.pop("ll"))
        if "anchor_ll" in p:
            p["anchor"] = list(proj(*p.pop("anchor_ll")))
        if "route_ll" in p:
            a, b = p.pop("route_ll")
            p["pts"] = lumen_geo.route(a, b, proj)
        if "path_ll" in p:                                   # waypoints (a sea lane), straight in Mercator
            p["pts"] = lumen_geo.path(p.pop("path_ll"), proj)
        for key, dst in (("along", ("x", "y")), ("anchor_along", ("anchor",))):
            if key in p:                                     # the point k of the way along a waypoint path
                v = p.pop(key)
                x, y = lumen_geo.point_along(lumen_geo.path(v["path"], proj), v["k"])
                if dst == ("anchor",):
                    p["anchor"] = [x, y]
                else:
                    p["x"], p["y"] = x, y


def scenes_for(job: Path, plan: dict):
    ws = lumen_timeline.words_of(job)
    scenes, total = lumen_timeline.build(plan, ws, geo_hook)
    rep = lumen_timeline.validate(scenes, ws, total)
    (job / "lumen").mkdir(exist_ok=True)
    (job / "lumen" / "scenes.json").write_text(json.dumps([{k: v for k, v in s.items() if k != "layers"} | {
        "layers": [{k: v for k, v in l.items() if k != "p"} | {"p": {k: v for k, v in (l.get("p") or {}).items() if k != "shapes"}}
                   for l in s["layers"]]} for s in scenes], indent=1, ensure_ascii=False), encoding="utf-8")
    (job / "lumen" / "validate.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    return scenes, total, rep


def film(job: Path, plan: dict, force: bool = False, engine=None, log=print) -> tuple:
    """-> (picture mp4, scenes, total). Renders only the scenes whose spec changed."""
    scenes, total, rep = scenes_for(job, plan)
    log(f"LUMEN: {len(scenes)} scenes, {total:.2f}s; validator {'OK' if rep['ok'] else 'FAILS: ' + '; '.join(rep['fails'])}")
    mp4s = lumen_render.render_all(scenes, job / "lumen" / "parts", force, log)
    pic = lumen_render.compose(scenes, mp4s, job / "_visual.mp4", total)
    return pic, scenes, total


# ── the plugin (make_video) ──────────────────────────────────────────────────────────────────────────────────────
def prepare(engine, script: str, job: Path, style: str, force: bool) -> None:
    import lumen_plan
    title = (job / "title.txt").read_text(encoding="utf-8").strip() if (job / "title.txt").exists() else ""
    lumen_plan.prepare(engine, script, job, style, title, force)


def assemble(engine, job: Path, mp3: Path, srt: Path, style: str, force: bool, burn_subs: bool) -> Path:
    import lumen_plan
    import lumen_sound
    final = job / "video.mp4"
    if final.exists() and not force:
        return final
    plan = lumen_plan.load(job)
    pic, scenes, total = film(job, plan, force, engine, lambda m: _log(engine, m))
    sound = lumen_sound.soundtrack(job, mp3, scenes, total, plan, lead=lumen_timeline.LEAD)
    shifted = job / "subs_lumen.srt"
    cues = engine._parse_srt_full(srt.read_text(encoding="utf-8"))
    L = lumen_timeline.LEAD
    ts = lambda x: f"{int(x // 3600):02d}:{int(x % 3600 // 60):02d}:{int(x % 60):02d},{int(round((x % 1) * 1000)) % 1000:03d}"
    shifted.write_text("\n".join(f"{i + 1}\n{ts(a + L)} --> {ts(b + L)}\n{t}\n" for i, (a, b, t) in enumerate(cues)), encoding="utf-8")
    cfg = ((engine.STYLE_INFO.get(style) or {}).get("look") or {}).get("lumen") or {}
    engine.USE_SOUND_BED = False                       # the score is ours (lumen_sound), no second bed under it
    engine._final_mux(job, sound, shifted, bool(burn_subs and cfg.get("captions")), add_qr=False, vignette=False)
    (job / "_visual.mp4").unlink(missing_ok=True)
    return final


def mux(pic: Path, sound: Path, out: Path) -> Path:
    """CLI-only mux (the plugin path uses make_video._final_mux)."""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(pic), "-i", str(sound), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-shortest", "-movflags", "+faststart", str(out)], check=True)
    return out


def check(out_dir: Path) -> dict:
    """Every device once (frame at 0.6 s of a scene that holds all of them) -> JS errors or OK."""
    import lumen_render as R
    g = lumen_genome.pick(name="liner")
    devs = [("lamp", {"x": 960, "y": 600, "r": 800, "col": g["lampC"]}), ("water", {"y": 620}), ("pier", {"x": 400, "y": 600}),
            ("liner", {"x": 1000, "y": 600, "w": 900}), ("gauge", {"x": 1500, "y": 260, "r": 120, "pop": 0, "v": 0.6, "redact": 0.4}),
            ("actor", {"x": 300, "y": 300, "s": 120, "c": [g["calm"], g["base"]], "seed": 2}),
            ("system", {"x": 1600, "y": 700, "s": 260, "open": 1, "beam": [-500, 0], "beamA": 0.6}),
            ("tag", {"s": "PŘÍLIŠ ŽLUŤOUČKÝ KŮŇ", "x": 96, "y": 135, "align": "left", "cols": g["tagCols"]}),
            ("label", {"s": "ŁÓDŹ · GROẞE STRAẞE", "x": 960, "y": 960}), ("stamp", {"s": "TAJNÉ", "x": 1500, "y": 420}),
            ("footnote", {"s": "Zdroj: „ěščřž“ — Gdańsk, Köln"}), ("timer", {"segs": [{"s": "3D", "t0": 0}, {"s": "10H", "t0": 0.1}]}),
            ("pin", {"x": 700, "y": 400}), ("trail", {"pts": [200, 900, 900, 700, 1700, 820], "reach": 1.0}),
            ("dim", {"a": 0.0})]
    layers = [dict(d=d, t0=0, z=i, space="screen" if d in ("tag", "label", "stamp", "footnote", "timer", "dim") else "world", p=p)
              for i, (d, p) in enumerate(devs)]
    sc = dict(id="check", dur=1.0, genome=g, cam=[], layers=layers)
    shots = R.stills(sc, [0.6], out_dir, "check")
    cards = dict(id="cards", dur=1.0, genome=g, cam=[], layers=[
        dict(d="chapter", t0=0, space="screen", p={"kicker": "KAPITOLA 1 · ROZDZIAŁ · KAPITEL", "title": "Ďábelská rychlost\nŻółć & Größe", "k0": 0, "t0": 0}),
    ])
    shots += R.stills(cards, [0.95], out_dir, "check_cards")
    return {"ok": True, "stills": [str(p) for p in shots]}


def _cli(argv: list) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="lumen.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("film")
    f.add_argument("job")
    f.add_argument("--plan", default="")
    f.add_argument("--force", action="store_true")
    s = sub.add_parser("stills")
    s.add_argument("job")
    s.add_argument("--at", default="0.5")
    s.add_argument("--scene", type=int, default=0)
    s.add_argument("--plan", default="")
    c = sub.add_parser("check")
    c.add_argument("--out", default=str(HERE / "assets" / "lumen" / "_check"))
    sub.add_parser("fonts")
    a = ap.parse_args(argv)
    if a.cmd == "fonts":
        from fontTools.ttLib import TTFont
        for name in ("KodeMono.ttf", "Montserrat-ExtraBold.ttf", "Montserrat-Book.ttf"):
            cm = TTFont(HERE / "assets" / "fonts" / name).getBestCmap()
            miss = "".join(ch for ch in GLYPHS if ord(ch) not in cm)
            print(f"{name}: {'OK' if not miss else 'MISSING ' + miss}")
        return 0
    if a.cmd == "check":
        print(json.dumps(check(Path(a.out)), indent=1))
        return 0
    job = Path(a.job)
    plan = json.loads(Path(a.plan or job / "lumen_plan.json").read_text(encoding="utf-8"))
    if a.cmd == "stills":
        scenes, total, rep = scenes_for(job, plan)
        print(json.dumps(rep, indent=1))
        sc = scenes[a.scene]
        ts = [float(x) for x in a.at.split(",")]
        for p in lumen_render.stills(sc, ts, job / "lumen" / "stills", sc["id"]):
            print(p)
        return 0
    pic, scenes, total = film(job, plan, a.force)
    import lumen_sound
    sound = lumen_sound.soundtrack(job, job / "audio.mp3", scenes, total, plan, lead=lumen_timeline.LEAD)
    out = mux(pic, sound, job / "lumen_test.mp4")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
