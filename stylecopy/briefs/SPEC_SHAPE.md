STYLE_SPEC.json — ONE JSON object with exactly these keys (values are examples of the TYPE; replace every one):
{
 "name": "2-4 evocative words naming the TECHNIQUE (never the channel)",
 "one_line": "one sentence a user reads on the style card",
 "shape": "footage_kit | map_world | illustration | presenter",
 "shape_evidence": "screen-time shares that decided the shape, e.g. 'map 88 %, footage 0 %, presenter 0 %'",
 "palette": {"ground": "#RRGGBB", "ink": "#RRGGBB", "accent": "#RRGGBB", "accent2": "#RRGGBB", "accent3": "#RRGGBB",
             "good": "#RRGGBB", "bad": "#RRGGBB", "muted": "#RRGGBB"},
 "fonts": [{"role": "hero | label | body | number | caption | mono", "look": "weight, case, tracking, outline…",
            "bundled_face": "a family from the bundled list"}],
 "captions": {"mode": "none | still | karaoke | pop | cluster | typewriter | shout | comic | pill | stack",
              "position": "bottom | lower_third | center | top", "size": 46,
              "colours": {"fill": "#RRGGBB", "outline": "#RRGGBB", "highlight": "#RRGGBB"}, "per_word": false},
 "grade": {"look": "words", "contrast": 1.05, "saturation": 0.9, "black": "#RRGGBB", "white": "#RRGGBB",
           "shadow_tint": "#RRGGBB", "highlight_tint": "#RRGGBB", "grain": 0.0, "vignette": 0.3, "ffmpeg": "eq=…"},
 "frame": {"aspect": "16:9", "border": "none | words", "letterbox": false, "texture": "none | words",
           "safe_zone": "where text may sit, % of W/H"},
 "transitions": [{"name": "snake_case", "when": "narration trigger", "dur": 0.4, "ease": "inOutCubic"}],
 "camera": {"idle": "what the camera does between events, with numbers", "moves": [{"name": "snake_case",
            "dur": 0.8, "ease": "outQuart", "when": "trigger"}], "motion_blur": true, "shake": "none | words"},
 "graphics": [{"type": "snake_case id", "name": "short name", "look": "anatomy, hex, px at 1080p",
               "motion": "entrance / idle / exit in frames at 30 fps with easing", "timing": "lands ±s on the word, holds s",
               "when_used": "narration trigger", "priority": "A | B | C", "refs": [12.4, 98.0]}],
 "text_treatments": [{"name": "snake_case", "look": "font, size px, case, colour, box", "motion": "…",
                      "when": "trigger", "max_words": 4}],
 "footage": {"share": 0.0, "sources": ["archive | stock | drone | screen | photos | none"], "treatment": "grade, framing"},
 "maps": {"use": "none | occasional | core", "engine": "terra | meridian | maps", "share": 0.0,
          "palette": {"land": "#RRGGBB", "ocean": "#RRGGBB", "border": "#RRGGBB", "highlight": "#RRGGBB",
                      "past_land": "#RRGGBB", "past_ocean": "#RRGGBB"}},
 "pacing": {"wpm": 160, "cuts_per_min": 0, "events_per_10s": 8, "hook_s": 40, "longest_hold_s": 3.0},
 "sound": {"music_moods": ["words"], "sfx_kit": [{"name": "whoosh", "when": "camera move"}],
           "mix": {"voice_lufs": -16, "bed_lu_under": 18}},
 "voice": {"character": "words", "gender": "male | female | any", "pace": "slow | measured | brisk | fast"},
 "script": {"structure": "acts with % of runtime", "hook_shape": "…", "sentence_rules": ["…"],
            "chapter_shape": "…", "ending": "…"},
 "avoid": ["things a builder must NOT do to stay faithful"],
 "fidelity_notes": ["what could not be measured or will be hard, honestly"]
}
maps.share = the map's share of screen time (0-1); past_land / past_ocean only when a second skin shows the past.
Shape: map_world = a map/globe world is the ground for most of the runtime (engine terra = physical relief/parchment
map with stickers and 3D; meridian = dark satellite map with neon fills; maps = Frontier's flat map scenes);
footage_kit = real footage/photos are the ground and graphics sit on or between them; illustration = drawn, animated,
collage or rendered-3D artwork is the ground; presenter = a person on camera talking for a large share. graphics:
8-20 entries, A first; never the channel's own watermark/wordmark/logo (identity, not technique). Hex = 6 digits. Numbers are numbers, not strings.
