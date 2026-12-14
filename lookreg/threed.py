"""lookreg.threed — 3D look presets (owned by the threed workstream).

Used only when a job has 3D on (local GPU). Mannequins stay faceless in every preset. adapt(genome, lang) returns
the look.threed fragment ({"preset": id}).
"""
from .common import entry

VERSION = "1.1-threed-fix-1003"

# the engine side: ~/pharos3d/f3d/engine/core/presets.js (synced to Frontier/threed/engine), reported in
# threed/catalog.json "presets" (desc + qa thresholds); the director texts: threed/director/looks.json. Frontier stamps
# look.preset on every scene (threed._video); 3D is LOCAL GPU ONLY (the farm refuses a job with 3D on).
_ST = dict(tier="stylised", tragedy_ok=False, avoid=["tragedy"])
_P = lambda **kw: dict({"engine": "core/presets.js", "needs": "job 3D switch on (local GPU)"}, **kw)  # noqa: E731

PRESETS = {
    "documentary": entry("today's 3D: stylized realism, faceless white mannequins, film light (no preset)",
                         status="approved", cost="paid", params=_P()),
    "san_andreas": entry("PS2-era San Andreas game look (2004): soft 640x448 frame upscaled, orange timecyc colour "
                         "filter, radiosity glow, a short brown-orange smog that swallows the distance, matte materials",
                         cost="paid", fits=["crime_org", "gaming", "culture", "internet", "sports"],
                         params=_P(stage="daylight streets, cars, the block; tripod framings, low angles, chase cams; hero within 60 m",
                                   sample="build/threed/sheet_presets.jpg row san_andreas + clips/san_andreas_street.mp4"), **_ST),
    "noir": entry("black-and-white film noir: crushed blacks, hot highlights, a hard key with crisp shadows, smoky "
                  "air, heavy grain", cost="paid", status="approved",
                  fits=["true_crime", "crime_org", "mystery", "espionage", "politics", "history_modern", "biography"],
                  params=_P(stage="night, dusk, interiors lit by one practical; silhouettes against light")),
    "diorama": entry("tilt-shift miniature world: a narrow sharp band across the hero, strong lens blur above and "
                     "below, toy-bright saturated colours, glossy plastic, the world moving on twos", cost="paid",
                     fits=["business", "geopolitics", "history_old", "history_modern", "culture", "tech", "nature"],
                     params=_P(stage="from above only (35-60 deg down, 30-150 m), bright day; towns, ports, convoys"),
                     **_ST),
    "cel": entry("cel-shaded graphic novel: the light in two hard steps, flat colour fields, bold black ink on figures, "
                 "vehicles and buildings (never on grass or trees), a painted simplified ground, no grain or motion blur",
                 cost="paid", fits=["crime_org", "espionage", "sports", "biography", "mystery", "gaming"],
                 params=_P(stage="bold silhouettes on simple backgrounds, medium/close people, no foliage in front of the hero"),
                 **_ST),
    "clay_lite": entry("stop-motion clay set: plasticine on every surface (thumb-pressed lumps, a waxy sheen, warm light "
                       "wrapping into the clay), pressed-flat colours, putty faceless puppets, a smooth modelled ground, "
                       "shallow miniature focus, the world on twos", cost="paid",
                       fits=["business", "history_old", "science", "culture", "health"],
                       params=_P(stage="small sets, medium/close, locked-off or gliding camera, clear gestures"),
                       **_ST),
    "hologram": entry("holographic evidence-room projection: figures, vehicles and buildings as glowing cyan edges and "
                      "rim light on a black void (ground and plants sink into the dark), scanlines, a slow scan sweep",
                      cost="paid", fits=["tech", "space", "science", "internet", "espionage", "finance_scandal"],
                      params=_P(stage="one isolated subject (figure, vehicle, building, device) filling the frame, "
                                      "orbit / push_in; ground and plants vanish"), **_ST),
    # Frontier 3D v3 (2026-10-04, WP8): fern's blue-night monochrome for 3D + archival films (styles/nocturne.json,
    # learned/fern_nocturne/STYLE.md); "draft" until Robin sees the sample — prefilter never offers it while an
    # approved preset fits. Needs the v3 engine's nocturne preset (core/presets_v3.js + director/looks.json).
    "nocturne": entry("blue-night monochrome reconstruction (fern): crushed blacks, moon-blue mids, one motivated light, "
                      "silhouettes rim-lit against haze and cloud, soft bloom, heavy vignette and grain; red kept for "
                      "danger; cut against real black-and-white archival film", cost="paid", status="draft",
                      fits=["war", "espionage", "true_crime", "history_modern", "biography", "regime"],
                      params=_P(stage="night skies and clouds, aircraft, blacked-out towns, interiors lit by one practical, "
                                      "a black void with a coloured slit light for the antagonist; real photos as desk "
                                      "prints (archive.* kinds), never a 3D face",
                                style="styles/nocturne.json", archive_share=0.3)),
}

REGISTRY = {"presets": PRESETS}
FROZEN = {"presets": ["documentary", "san_andreas", "noir", "diorama", "cel", "clay_lite", "hologram"]}


def adapt(genome: dict, lang: str = "en") -> dict:
    """genome -> {"threed": {"preset": id}} look fragment (threed workstream). {} = today (no valid preset named).
    A tragedy never gets a stylised / not-tragedy_ok preset (SPEC 7.6): it falls back to documentary. Only the preset
    is written: on the 3d channel it merges into the channel's own shares; on a footage channel threed._cfg reads a
    preset-only look.threed as a 10-15 % accent (and 3D still needs the job's 3D switch)."""
    g = genome if isinstance(genome, dict) else {}
    t = g.get("threed") if isinstance(g.get("threed"), dict) else {}
    p = str(t.get("preset") or "").strip().lower()
    if p not in PRESETS:
        return {}
    an = g.get("analysis") if isinstance(g.get("analysis"), dict) else {}
    tragic = bool(an.get("tragedy")) or "tragedy" in (an.get("tone") or [])
    e = PRESETS[p]
    if tragic and (not e.get("tragedy_ok", True) or e.get("tier") == "stylised"):
        p = "documentary"
    return {"threed": {"preset": p}}


def demo() -> str:
    """The registry as text (+ where the rendered contact sheet is). The sheet is rendered on a rented GPU pod (Robin,
    2026-10-03: "muzes na cloud urenderovat"): ~/.frontier-learn/autostyle2/build/threed/cloud/jobs.py start / submit
    jobN / wait N / stop -> cloud/jN/, then cloud/final_sheet.py -> build/threed/sheet_presets.jpg + clips/."""
    rows = [f"{k:12s} {e['status']:8s} {e['tier']:11s} tragedy_ok={e['tragedy_ok']!s:5s} {e['desc']}" for k, e in PRESETS.items()]
    return "\n".join(rows + ["sheet: ~/.frontier-learn/autostyle2/build/threed/sheet_presets.jpg"])


if __name__ == "__main__":
    print(demo())


# Orchestrator approval 2026-10-04 17:00: Robin on the 3D v3 Anthropoid sample (fern's look), relayed by the 3D session:
# "wtf to je extrémně dobrý" — the nocturne preset is approved.
if "nocturne" in PRESETS:
    PRESETS["nocturne"]["status"] = "approved"
