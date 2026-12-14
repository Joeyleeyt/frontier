"""logointro — channel logo intros (Robin 2026-10-21: "nauč se dělat intra z log pro kanály… extrémně kreativní").

A logo (PNG / JPG / WebP / SVG) or just the channel name → 3–8 s intros, 1920x1080 @ 30 fps with sound, in several
creative variants, each in the channel's brand kit (look.brand of its Frontier style, or a brand profile's colour).
Separate from the edit library (xedit/) by design: intros and logos are their own feature.

    prep.py      logo → keyed RGBA, signed-distance field, outline coordinates, reveal clocks, islands, particles, title
    render.py    the WebGL2 page in headless Chromium (GPU first, SwiftShader fallback) → H.264 + the variant's cue sheet
    sound.py     the cue sheet → sound design from the Epidemic kit (assets/sfx/es/logointro, MCP only) or synthesis
    make.py      one call: prep → render → mix → mux for every variant
    js/          core.js (HDR → motion blur → bloom → filmic finish), glsl.js, kit.js, v_<variant>.js

Variants (VARIANTS): neon · smoke · glitch · gold · globe · ink · extrude · chapter · particles · film · vhs — vibe.py picks
them by the channel's topic and vibe.

    python3 -m logointro make --logo logo.png --name "Channel" --style documentary --out DIR [--variants neon,globe]
"""
from __future__ import annotations

VARIANTS = {
    "neon": {"name": "Neon", "cz": "Neon", "suits": "drama, true crime, people, nightlife, gaming",
             "what": "orbs streak onto the outline, a neon sign lights up, a smoke ring opens a dramatic sky"},
    "smoke": {"name": "Smoke", "cz": "Kouř", "suits": "documentary, mystery, history, war",
              "what": "the mark condenses out of drifting smoke and locks with a hit and a rim of light"},
    "glitch": {"name": "Signal", "cz": "Signál", "suits": "tech, AI, internet culture, business, explainers",
               "what": "a CRT switches on, the mark boots out of torn bands and scrambled shapes, a tech ground"},
    "gold": {"name": "Prestige", "cz": "Zlato", "suits": "history, wisdom, luxury, finance, biography",
             "what": "light writes the edges, a softbox sweep turns the face to metal, an anamorphic flare"},
    "globe": {"name": "World", "cz": "Glóbus", "suits": "geography, geopolitics, travel, brands, documentary",
              "what": "a dotted globe turns, places light up and arcs fly, the globe match-cuts into the mark"},
    "ink": {"name": "Ink", "cz": "Inkoust", "suits": "history, philosophy, art, teaching, storytelling",
            "what": "ink blots bloom on paper and draw back into the mark, spatter stays, a dry-brush stroke"},
    "extrude": {"name": "Monument", "cz": "Monument 3D", "suits": "brands, sport, finance, business, big personalities",
                "what": "the mark as a solid bevelled 3D object, the camera flies round it onto a glossy floor"},
    "chapter": {"name": "Chapter", "cz": "Kapitola", "suits": "crime, history, investigations, Czech documentary",
                "what": "the mark as a metal title over a collage of the channel's objects toned in the brand colour, its line typed under it"},
    "particles": {"name": "Swarm", "cz": "Částice", "suits": "tech, science, space, big ideas, sport",
                  "what": "a galaxy of motes in the brand's light flies into the mark, it locks with a pulse, the wind takes it at the end"},
    "film": {"name": "Archive", "cz": "Film", "suits": "history, old stories, sport legends, true crime, nostalgia",
             "what": "a film leader counts 3-2-1, the reel burns through, the mark is projected with grain, weave and halation, the reel runs out"},
    "vhs": {"name": "Tape", "cz": "VHS", "suits": "90s and 2000s nostalgia, internet culture, gaming, music, found footage",
            "what": "the VCR's blue screen and PLAY, tracking noise, the mark on tape with bleeding colour and a tearing bottom band, STOP folds it away"},
}


def variants() -> dict:
    return dict(VARIANTS)
