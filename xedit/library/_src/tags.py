"""library/_meta.json — the look groups, the paid / slow work and the measured render cost of EVERY template, kept apart from the
family files (they are written by several generators; expand.load() merges _meta.json into a template only where the template
itself leaves the field empty).

  looks              the look groups a template belongs to (README "Look groups"): the director keeps ONE look per video and
                     varies the devices inside it
  needs              {cutout, plate, page, footage, usd}: what its REQUIRED slots cost before rendering (WaveSpeed cut-out
                     $0.004 · an AI plate $0.03 when no real photo exists · a pagecap capture · a footage clip)
  cost_ms_per_frame  draw ms of one frame in the preview browser (mean of the sampled frames, previews/_report.json) ×
                     the frames' expected draws: 1.0 for stepped looks (spec shutter 1: one draw per frame, held poses
                     repeat for free), 1.8 for smooth looks (fast shutter: measured 1.73 ww2 / 1.91 MrBeast draws per frame,
                     frontier_refs/xedit/speed/LOG.md §15-16)
  cost               {draw_ms, max_ms, draws, stamp}: the numbers behind it

    python3 xedit/library/_src/tags.py            (after `expand previews` of the families whose cost should be refreshed)
"""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from lib2common import LIB, needs_of                                 # noqa: E402
from xedit.library import expand as lib                             # noqa: E402

LOOK_GROUPS = {
    "dark-archival": "real archival photos and documents on dark boards / desks, red as the only hot colour, typewriter facts (INTEL, DOSSIER, CASEFILE, ROSTER boards)",
    "diorama": "real cut-out people and objects in a 2.5D world: a defocused plate, parallax, grade and light carry the mood (COBRA, FACES)",
    "painted": "painted / AI sets with candle-light, ink and occluders, serif titles (EMBER, SHOWCASE, GALLERY)",
    "paper-collage": "screen-printed paper: torn windows, grey outlined cut-outs, stamps, red strings, 12-15 poses/s (GAMBIT, HEADS, CASEFILE)",
    "flat-graphic": "flat-vector heroes, maps and numbers on a single-colour field (BLUEPRINT)",
    "page": "real web / newspaper pages filmed as objects: tilted planes, markers, selections (PAGES)",
    "screen-digital": "screens, phones, UI cards, LED glitches and neon numbers (META, the YouTube cards)",
}
FAMILY_LOOKS = {"cobra": ["diorama"], "ember": ["painted"], "showcase": ["painted", "paper-collage"], "gambit": ["paper-collage", "flat-graphic"],
                "intel": ["dark-archival", "paper-collage"], "pages": ["page"], "blueprint": ["flat-graphic"], "roster": ["dark-archival", "diorama"],
                "heads": ["paper-collage", "dark-archival"], "dossier": ["dark-archival"], "gallery": ["painted"], "meta": ["screen-digital", "diorama"],
                "casefile": ["dark-archival", "paper-collage"], "faces": ["diorama"]}
OVERRIDE = {                                                         # templates whose device belongs to a second look as well
    "cobra.yt_proof": ["diorama", "screen-digital"], "cobra.yt_pair": ["diorama", "screen-digital"], "cobra.x_online_origin": ["diorama", "screen-digital"],
    "intel.surveillance_frame": ["dark-archival", "screen-digital"], "roster.alias_cards": ["screen-digital", "dark-archival"],
    "showcase.page_highlight": ["painted", "page"], "gambit.tv_stage": ["paper-collage", "screen-digital"], "gambit.headline_strip": ["paper-collage", "page"],
    "gambit.document_stamp": ["paper-collage", "page"], "intel.newspaper_flyin": ["dark-archival", "page"], "dossier.front_page": ["dark-archival", "page"],
    "dossier.page_stain": ["dark-archival", "page"], "pages.post_over_page": ["page", "screen-digital"], "pages.progress_race": ["page", "screen-digital"],
    "pages.censor_scroll": ["page", "screen-digital"], "casefile.desktop_caption": ["dark-archival", "screen-digital"], "meta.screen_turn": ["screen-digital"],
    "meta.glitch_cut": ["screen-digital"], "meta.phone_reveal": ["screen-digital"], "gallery.leak_montage": ["painted", "dark-archival"],
    "gallery.ember_hold": ["painted", "dark-archival"], "intel.whip_cut": ["dark-archival", "paper-collage", "diorama"], "dossier.glitch_reframe": ["dark-archival", "screen-digital"],
    "roster.crowd_rise": ["dark-archival", "diorama"], "roster.red_drips": ["dark-archival", "diorama"], "cobra.flatlay_era": ["diorama", "painted"],
    "ember.number_card": ["painted", "dark-archival"], "ember.quote_card": ["painted", "dark-archival"],
}
SMOOTH_DRAWS = 1.8


def main():
    T = lib.load(refresh=True)
    rep = json.loads((LIB / "previews" / "_report.json").read_text(encoding="utf-8"))
    meta_p = LIB / "_meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    missing_cost = []
    for tid, t in sorted(T.items()):
        m = meta.get(tid, {})
        fam = t.get("family") or tid.split(".")[0]
        m["looks"] = OVERRIDE.get(tid) or t.get("looks") or FAMILY_LOOKS.get(fam, [])
        m["needs"] = needs_of(t) if not t.get("parts") else _combo_needs(t, T)
        r = rep.get(tid)
        if r and r.get("avg_ms"):
            stepped = _stepped(t, T)
            draws = 1.0 if stepped else SMOOTH_DRAWS
            m["cost_ms_per_frame"] = round(float(r["avg_ms"]) * draws, 1)
            m["cost"] = {"draw_ms": r["avg_ms"], "max_ms": r.get("max_ms"), "draws": draws, "stamp": r.get("stamp")}
        else:
            missing_cost.append(tid)
        meta[tid] = m
    for k in [k for k in meta if k not in T]:
        meta.pop(k)
    meta_p.write_text(json.dumps(meta, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    costs = sorted((m["cost_ms_per_frame"], k) for k, m in meta.items() if m.get("cost_ms_per_frame"))
    med = costs[len(costs) // 2][0] if costs else None
    print(f"_meta.json: {len(meta)} templates · cost for {len(costs)} (median {med} ms/frame, slowest {costs[-3:] if costs else None})")
    if missing_cost:
        print(f"  no preview measurement yet: {len(missing_cost)} — {missing_cost[:12]}")


def _stepped(t, T):
    """stepped look = one draw per frame: the spec asks for shutter 1 (GAMBIT / INTEL / CASEFILE / DOSSIER / HEADS clocks)"""
    if t.get("parts"):
        return all(_stepped(T[p["template"]], T) for p in t["parts"] if p["template"] in T)
    sp = t.get("spec") or {}
    return sp.get("shutter") == 1 or t.get("family") in ("gambit",)


def _combo_needs(t, T):
    n = {"cutout": 0, "plate": 0, "page": 0, "footage": 0}
    for p in t["parts"]:
        pt = T.get(p["template"])
        if not pt:
            continue
        pn = needs_of(pt)
        for k in n:
            n[k] += pn.get(k, 0)
    seen = {}                                                        # the same combo slot mapped into several parts is ONE asset
    for p in t["parts"]:
        for ps, cs in (p.get("slots") or {}).items():
            seen.setdefault(cs, []).append((p["template"], ps))
    for cs, uses in seen.items():
        if len(uses) > 1:
            sd = (t.get("slots") or {}).get(cs) or {}
            if sd.get("required"):
                k = {"cutout_person": "cutout", "cutout_object": "cutout", "place_photo": "plate"}.get(sd.get("type"))
                if k:
                    n[k] -= len(uses) - 1
    n = {k: max(0, v) for k, v in n.items()}
    n["usd"] = round(n["cutout"] * 0.004 + n["plate"] * 0.03, 3)
    return n


if __name__ == "__main__":
    main()
