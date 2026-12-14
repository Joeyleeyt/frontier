"""intros/whois/preset.py — P12 WHO IS as a beat sheet in intros/presets.py's format (data only; the integrator merges it
into presets.PRESETS / ORDER / BUILT — see ~/frontier_refs/v6/HOOKS/whois.md). Learned 1:1 from heyiamlloyd's
"Who is Daryl Morey" (x.com/heyiamlloyd/status/1928038465507127449), replicated on Kim Yo Jong 2026-10-15.

Unlike P1-P11 it is a self-contained COLD OPEN WITH ITS OWN SOUND (real people saying the name, one real sentence,
a beat): it is PREPENDED to the video (the narration starts after it), never laid over the narration.
"""
from __future__ import annotations


def B(slot, fn, t, words, device, need="none", anchor="sentence", off_f=-4, picture="", sound="", **kw):
    d = {"slot": slot, "fn": fn, "t": t, "words": words, "device": device, "need": need, "anchor": anchor,
         "off_f": off_f, "picture": picture, "sound": sound}
    d.update(kw)
    return d


P12 = {
    "id": "P12", "name": "WHO IS", "family": "F7 2.5D REVEAL MODULE (screens filmed as a camera)",
    "refs": ["x.com/heyiamlloyd/status/1928038465507127449 (5.1 s)", "~/frontier_refs/whois (study + replica)"],
    "use_when": "a film about ONE living or recent public person the audience half-knows — a biography, a 'who is X', "
                "a rise / power / mystery story; the name is said often on TV news (the voices are real clips)",
    "title_rx": r"\bwho is\b|\bwho was\b|kdo je|kdo byl|kim jest|kim był|wer ist|wer war|\bthe (rise|truth) of\b|sister|"
                r"\bceo\b|founder|dictator|heir|successor",
    "len_s": (5.0, 7.5), "vo_words": (0, 0), "needs": {"voice:name_clips": 3, "photo:person": 3, "doc:headline": 4},
    "fallback": "P8",
    "pace_shape": "burst", "title_system": "name_is_title", "text_posture": "real_screens_only",
    "music_posture": "beat_drop_0.22s", "bed_db": -17.0, "booms_max": 1, "transition_lang": "whip_settle",
    "stepped": None, "prepend": True,
    "silences": [],
    "beats": [
        B("S0", "search", (0.0, 0.72), (0, 0), "search_type_autocomplete", "none", "first_word", 0,
          "a search page in perspective, 'Who is' + the first name typed in ≤ 4 steps; the autocomplete offers a "
          "FAMOUS NAMESAKE + 'married to' (the joke), then typing goes on", "keys; the beat drops at 0.22 s"),
        B("S1", "punch_in", (0.72, 1.0), (0, 0), "punch_in_cut", "none", "name", -2,
          "1.25× closer, the full name with its last letters offered by autocomplete, the row picked (blue bar, "
          "pointer)", "name 1 (a real person says the name)"),
        B("S2", "photo_windows", (1.0, 1.48), (0, 0), "desktop_windows_media", "photo:person", "name", 0,
          "a desktop; window 1 opens with a push, windows 2 and 3 slam in from the sides in 2 frames, all three real "
          "photos of the SAME face (faceid)", "slide + two slams; name 2"),
        B("S3", "dive", (1.48, 2.23), (0, 0), "rack_focus_dive", "photo:person", "name", 0,
          "the camera dives into the middle photo: everything soft, then the middle face snaps sharp, the side photos "
          "stay blurred; slow push, exit ramp", "whoosh into the dive"),
        B("S4", "name_black", (2.23, 3.05), (0, 0), "highlight_box_headline", "doc:headline", "name", -5,
          "a REAL headline, the name in a black box (page inverted inside), iris focus on the box, whip-in that "
          "settles in 3 frames, exits upward", "whip; name 3"),
        B("S5", "name_red", (3.05, 4.22), (0, 0), "highlight_box_headline", "doc:headline", "name", -3,
          "another outlet's headline, the name in a red box (page × red), slow push, exits left", "name 4"),
        B("S6", "key_black", (4.22, 4.77), (0, 0), "highlight_box_headline", "doc:headline", "key", 0,
          "a headline with the KEY WORD boxed black, landing on the stressed vowel of the key word in the real "
          "sentence", "the sentence (a real anchor/reporter) + a low hit"),
        B("S7", "key_red", (4.77, 4.97), (0, 0), "highlight_box_headline", "doc:headline", "key", 0,
          "another outlet, the key word in red, pulling back", "whip"),
        B("S8", "public", (4.97, 6.27), (0, 0), "highlight_box_headline", "doc:forum", "end", 0,
          "a public forum / Q&A page with the key word boxed, slow pull-back to the end", "the sentence's tail"),
    ],
    "knobs": ["joke", "key_word", "box_colours", "wallpaper", "music"],
    "three_d": "none — numpy/OpenCV 2.5D camera (intros/whois/xcam.py), no Chromium for the picture",
    "render": "built: intros.whois.run.make(who, work, out, about=..., key=..., lang=..., mv=...) ~2-6 min",
}


def register(presets_module) -> None:
    """For a test or an integrator that wants P12 live without editing presets.py: adds it in memory."""
    p = presets_module
    p.PRESETS.setdefault("P12", P12)
    if "P12" not in p.ORDER:
        p.ORDER.append("P12")
    p.BUILT.add("P12")
