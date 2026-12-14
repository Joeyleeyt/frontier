"""COMBO templates of the older families (library/combos.json) — multi-beat sequences of existing templates (`parts`, see
expand.expand_parts): the order the replicas cut them in, one brand through all parts, a hard cut (lib2_part_cut) at every
seam. A combo's slots are the union of what its parts need (same name = the same picture / text in every part that maps it),
so the director fills ONE slot set for a 6-20 s sequence. Each combo cites the replica / study whose order it follows.
    python3 xedit/library/_src/combos.py
"""
import copy
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from lib2common import *                                            # noqa: F401,F403
from xedit.library import expand as lib                             # noqa: E402

LOOKS = {"cobra": ["diorama"], "pages": ["page"], "ember": ["painted"], "gambit": ["paper-collage", "flat-graphic"], "intel": ["dark-archival", "paper-collage"],
         "showcase": ["painted", "paper-collage"], "blueprint": ["flat-graphic"], "roster": ["dark-archival", "diorama"],
         "dossier": ["dark-archival"], "gallery": ["painted"], "meta": ["screen-digital", "diorama"], "faces": ["diorama"]}


def combo(cid, title, use_when, parts, notes, preview_t=None, options=None, docs=None, example_over=None, shares=None):
    """parts: [(template id, {part slot: combo slot}, {part option: value or '{opt:x}'}[, seam])]; the combo's slot defs, example and
    duration come from the parts (a slot is required when any part requires it). seam = a transition skill on the cut INTO that
    part: {"skill", "dur", "lead" (s before the cut), "params"}."""
    fam = cid.split(".")[0]
    slots, example, P, brand = {}, {}, [], []
    for k, part in enumerate(parts):
        tid, smap, omap = part[:3]
        t = lib.get(tid)
        ex = t.get("example") or {}
        for ps, cs in smap.items():
            sd = copy.deepcopy(t["slots"][ps])
            if cs in slots:
                if sd.get("required"):
                    slots[cs]["required"] = True
            else:
                slots[cs] = sd
            if cs not in example and ps in ex:
                example[cs] = ex[ps]
        missing = [s for s, sd in (t.get("slots") or {}).items() if sd.get("required") and not sd.get("kit") and s not in smap]
        assert not missing, f"{cid}: part {tid} needs {missing}"
        p = {"template": tid, "slots": dict(smap)}
        if omap:
            p["options"] = dict(omap)
        if shares:
            p["share"] = shares[k]
        if len(part) > 3 and part[3]:
            p["seam"] = dict(part[3])
        P.append(p)
        for b in t.get("brand") or []:
            if b not in brand:
                brand.append(b)
    for cs, d in (docs or {}).items():
        slots[cs]["doc"] = d
    example.update(example_over or {})
    rng = lib.combo_range(P)
    rng = [rng[0], min(rng[1], 14.0)]                                   # one composition ≤ 14 s (selftest / director rule)
    dd = sum(float(lib.get(p["template"]).get("dur_default") or sum(lib.get(p["template"])["dur"][:2]) / 2) for p in P)
    t = {"id": cid, "family": fam, "title": title, "use_when": use_when, "slots": slots, "parts": P, "dur": rng,
         "dur_default": round(min(rng[1], max(rng[0], dd)), 2), "brand": brand, "example": example, "notes": notes, "looks": LOOKS[fam]}
    if options:
        t["options"] = options
        t["example_options"] = {k: v["default"] for k, v in options.items() if "default" in v}
    if preview_t:
        t["preview_t"] = preview_t
    return t


S = lambda *names: {n: n for n in names}                             # same-name mapping
T = []

# ── COBRA (r06 Oswald · r12 rise & fall) ───────────────────────────────────────────────────────────────────────────────
T.append(combo("cobra.x_online_origin", "r12 act 1-3: two real video cards on the icon wall → the spotlight opens on the photo where it began",
               "Opening on a story the internet already knows: two real YouTube cards about it rise on the icon wall with a carousel pan, then a hard cut to the origin photo, a spotlight iris opening on it with the date.",
               [("cobra.yt_pair", S("thumbnail_a", "title_a", "views_a", "thumbnail_b", "title_b", "views_b", "channel"), None),
                ("cobra.iris_flashback", {"photo": "origin", "date": "date", "caption": "caption"}, None)],
               "replicas/r12 0-8.4 s (theranos R12 1:1): the cards are the proof it is big, the iris is the way back to the start. Study r12 §1-3.",
               docs={"origin": "the real photo where the story began (the stage, the lab, the first office)"}, preview_t=[1.2, 3.6, 5.6, 7.4]))
T.append(combo("cobra.x_rise_fall", "r12 act 3-4: the neon coin springs, flips, cracks and shatters → red arrows crash behind the person",
               "A rise and fall in money (a valuation, a fortune) and the person who carries it: the neon coin with the figure springs up, flips, cracks and shatters over the photo, then the person stands in their world while red arrows crash behind them.",
               [("cobra.coin_shatter", S("photo", "object", "ring"), None), ("cobra.crash_arrows", S("person", "place", "stat"), None)],
               "replicas/r12 8.4-17.8 s: coin_flip_reveal → crack_shatter → the subject in front of the tinted set with crash_arrows_behind. Study r12 §4-5.",
               preview_t=[1.0, 2.6, 4.2, 5.6, 7.2]))
T.append(combo("cobra.x_person_open", "r06 introduction: the place enters as a glow card → the person, the date and the name in their world",
               "First meeting with a person in their place and time: a glow card names the place over the painted world, then the person stands there, the date types, the name cascades beside them and the face is scanned.",
               [("cobra.place_card", {"photo": "place_card", "place": "place", "place_name": "place_name"}, None),
                ("cobra.intro_name_date", S("person", "place", "name_lines", "date"), None)],
               "replicas/r06_oswald: place card → introduction (date, name stack, face scan) in ONE painted world (the same plate).",
               docs={"place_card": "a real photo of the place (shown as the glowing card)"}, preview_t=[0.8, 2.2, 4.0, 5.8]))
T.append(combo("cobra.x_downfall", "r06 downfall: the charges float as headline strips round the person → the cell doors close",
               "A person's fall in two beats: the charges / headlines float as strips round them in their world, then cell bars close across the frame with the date.",
               [("cobra.charges_list", S("person", "place", "lines"), None), ("cobra.arrest_bars", S("person", "place", "date"), None)],
               "replicas/r06_oswald (arrest act): charges_list → arrest_bars on the same plate, the bars cut in on the hard seam.",
               preview_t=[0.8, 2.6, 4.6, 6.0]))

# ── PAGES (ww2_pages · r14 MrBeast) ────────────────────────────────────────────────────────────────────────────────────
T.append(combo("pages.x_day_of", "WW2 pages: the date types over the defocused front page → the headline is brushed → a line of the article is marked",
               "Opening on a day and what was written about it: the date types over the real front page, the camera pushes onto its headline and a red brush marks it, then a hard cut to a real article whose key line is marked word by word.",
               [("pages.date_headline", {"date": "date", "page": "front", "backdrop": "backdrop"}, None), ("pages.marker_read", {"page": "article"}, {"look": "pg_white"})],
               "replicas/ww2_pages: the date → the day's paper → the record. Study ww2_pages: one fact per page, the camera never rests.",
               docs={"front": "pagecap capture of the day's front page (box 'headline')", "article": "pagecap capture of an article / record (words 'hl' = the line read)"},
               example_over={"article": "assets/pages/ww2_milestone.jpg"}, preview_t=[0.6, 2.6, 4.4, 6.4, 7.6]))
T.append(combo("pages.x_profile_open", "r14 opener: a date types → S-curve travel to the round portrait → the real page reveals → a line on the next page is marked",
               "Intro of a person / channel / institution through their real pages: a date types, the camera travels down to the round portrait alone, their page reveals around it, then a hard cut to a second page whose key line is marked.",
               [("pages.date_portrait_open", S("date", "page", "portrait", "backdrop"), None), ("pages.marker_read", {"page": "page2"}, {"look": "pg_white"})],
               "replicas/r14_mrbeast 0-9 s: type → travel → isolate/reveal, then the cut to the watch page with the marker.",
               docs={"page2": "pagecap capture of the second page (words 'hl' = the line read)"}, example_over={"page2": "assets/pages/ww2_milestone.jpg"},
               preview_t=[1.0, 3.0, 5.2, 7.0, 8.6]))

# ── EMBER (r08) ────────────────────────────────────────────────────────────────────────────────────────────────────────
T.append(combo("ember.x_date_person", "r08: the year glows behind the candle → the person in a backlit doorway",
               "Opening a chapter on a year and the person it belongs to: the year glows behind a candle on the painted desk, then a hard cut to the person standing in a backlit doorway with their place-and-year kicker and name.",
               [("ember.date_card", {"place": "place", "foreground": "foreground", "date": "date", "kicker": "date_kicker"}, None),
                ("ember.person_intro", {"place": "place_b", "person": "person", "kicker": "kicker", "name": "name"}, None)],
               "replicas/r08_ember: date card → person intro, hard cut on the music beat; both painted sets.",
               docs={"date_kicker": "optional: the small line under the year ('Los Alamos')", "place_b": "the painted doorway set the person stands in"},
               preview_t=[1.0, 2.8, 4.6, 6.4]))
T.append(combo("ember.x_guilty_verdict", "r08: red ink floods the guilty → the ink closes and tears open on the verdict word",
               "The verdict on a group: red ink floods the people found guilty in their painted set, then black ink closes over it and tears open on the verdict word over the next set.",
               [("ember.guilty_ink", S("place", "foreground", "people", "caption"), None), ("ember.verdict_tear", {"place_a": "place", "place_b": "place_b", "verdict": "verdict"}, None)],
               "replicas/r08_ember (verdict act): guilty_ink → verdict_tear; the tear reveals the next world instead of a cut to black.",
               preview_t=[1.0, 3.0, 5.0, 7.2]))

# ── GAMBIT (r07) ───────────────────────────────────────────────────────────────────────────────────────────────────────
T.append(combo("gambit.x_when_who", "r07: a giant year behind the landmark → the person in the torn window with name tag and props",
               "Setting the scene and its main player: a giant year rises behind the landmark with the place, then a hard cut to the person in the torn blue window with their name, role and mirrored props.",
               [("gambit.year_landmark", S("year", "location", "landmark", "top"), None),
                ("gambit.person_intro", S("person", "name", "role", "prop"), None, {"skill": "tear_away", "dur": 0.25, "params": {"seed": 7}})],
               "replicas/r07_gambit: when/where poster → who poster; the first poster rips along a jagged tear and its halves slide off onto the next (tear_away on the seam, 0.25 s).",
               preview_t=[1.0, 3.0, 4.75, 5.4, 7.0]))
T.append(combo("gambit.x_showdown", "r07: two head-tokens face off on the red board → the red verdict stamp hits the loser",
               "A conflict and its outcome: two head-tokens face each other on the red chess board with the title, then a hard cut to the loser in the torn window as a red stamp hits him.",
               [("gambit.versus_board", S("head_a", "head_b", "title"), None),
                ("gambit.verdict_stamp", {"person": "head_b", "stamp": "stamp", "tag": "tag"}, None, {"skill": "smear_exit_cut", "dur": 0.2, "lead": 0.2, "params": {"px": 40, "dir": [1, 0]}})],
               "replicas/r07_gambit: versus → verdict; the board streaks sideways for 3 pose steps before the hard cut (smear_exit_cut); head_b is the one the stamp hits.",
               docs={"head_b": "the second player — the one the verdict stamp hits (cut-out)"}, preview_t=[1.0, 3.0, 4.8, 6.6]))

T.append(combo("gambit.x_title_rank", "r07: one object on the blue pedestal names the topic → it goes soft and cuts to the three-pedestal ranking",
               "A ranking introduced by its topic: one object stands on the blue pedestal with the title, the poster goes soft and a little bigger and hard-cuts on a sub-boom to the 3-2-1 ranking of three items.",
               [("gambit.title_stage", S("object", "title"), None),
                ("gambit.ranking", S("items", "labels"), None, {"skill": "blur_out_cut", "dur": 0.13, "lead": 0.13, "params": {"px": 12, "zoom": 0.03}})],
               "replicas/r07_gambit: title stage → ranking; blur_out_cut (2-3 soft steps, +3 % scale) hides the cut (study r07 §8: never a dissolve).",
               preview_t=[1.0, 2.6, 3.4, 5.0, 6.2]))

# ── INTEL (r02 · r09 · r11) ────────────────────────────────────────────────────────────────────────────────────────────
T.append(combo("intel.x_case_intro", "r02: the kicker types and the title flickers on → the dossier card → the stamp slams on the document",
               "Opening a case file: a small red kicker types and the title flickers on over the place, then the target's dossier card (seal, photo, typed bullets), then a red stamp slams on the real document.",
               [("intel.kicker_title", S("place", "kicker", "title"), None), ("intel.dossier_card", S("place", "photo", "seal", "label", "lines"), None),
                ("intel.stamp_file", S("doc", "stamp", "ref", "place"), None)],
               "replicas/r02_kal858: title → dossier → stamp, every beat a hard cut into motion.", preview_t=[1.0, 3.4, 5.6, 8.0]))
T.append(combo("intel.x_unknown_to_name", "r11: an investigation collage round a crimson silhouette → the real photograph tears over it, relabelled with the name",
               "An unknown person becomes a name: the investigation collage builds round a crimson silhouette with the open question, then the real photograph tears over the silhouette and the neon label changes to the name.",
               [("intel.unknown_collage", S("paragraph", "place", "profile", "frontal", "eyes", "mask", "label"), None),
                ("intel.unmask", {"paragraph": "paragraph", "place": "place", "portrait": "portrait", "label_before": "label", "label": "name"}, None)],
               "replicas/r11_fifthman: collage → unmask with the label carried over ('the fifth?' → 'Kim Philby').",
               docs={"name": "the name the label changes to ('Kim Philby')"}, preview_t=[1.0, 3.0, 5.0, 7.0]))

# ── SHOWCASE (the showcase film) ───────────────────────────────────────────────────────────────────────────────────────
T.append(combo("showcase.x_cold_open", "Showcase cold open: crane onto the painted scene with the date hanging in it → place card, then the person rises with typed tags",
               "The film's first two beats: the camera cranes onto the painted scene where the date hangs, then a hard cut to the place card and the person rising with their typed name tags.",
               [("showcase.cold_open", S("place", "foreground", "title", "forms"), None),
                ("showcase.named_tags", {"place": "place_b", "card": "card", "card_tag": "card_tag", "person": "person", "tag": "tag", "sub": "sub"}, None)],
               "showcase film 0-10 s (study showcase): cold open → named tags.", docs={"place_b": "the set of the second beat (painted or real)"},
               preview_t=[1.2, 3.6, 6.0, 8.6]))
T.append(combo("showcase.x_photos_facts", "Showcase: archive photos slam onto the wall on the beat → typed facts over the photo",
               "A run of evidence then what it proves: real archive photos slam onto the wall one per beat with a caption, then a hard cut to a photo with the documented facts typing over it.",
               [("showcase.photo_cascade", S("cards", "caption"), None), ("showcase.facts_on_photo", {"place": "place", "facts": "facts", "tag": "tag"}, None)],
               "showcase film (evidence act): photo_cascade → facts_on_photo.", preview_t=[1.0, 3.0, 5.0, 7.4]))

# ── BLUEPRINT: no combo — the quad pack keeps ONE stage per spec (bp_stage); a second blueprint part in the same spec
#    never draws (blueprint.x_hero_story rendered the first title for 14 s). Blueprint sequences stay separate compositions.

# ── ROSTER (r13) ───────────────────────────────────────────────────────────────────────────────────────────────────────
T.append(combo("roster.x_hero_drain", "r13: the subject rises big, the real name types on → the colour drains out of him",
               "The main subject of a list video and the turn: he rises big in front of the dusty plate while his real name types on, then the colour drains out of him on the beat drop ('long before…').",
               [("roster.hero_name", S("hero", "name"), None), ("roster.colour_drain", S("hero"), None)],
               "replicas/r13_dictators: hero_name → colour_drain on the same cut-out.", preview_t=[1.0, 2.8, 4.6, 6.2]))

# ── the new families' own two-beat combos ──────────────────────────────────────────────────────────────────────────────
T.append(combo("dossier.x_year_question", "r04: the year pops huge beside the face → the hook question lands word by word in a red label",
               "Opening on a person and the question about them: the year of the event pops in huge grey digits beside the portrait with a red caption, then a hard cut and the hook question lands word by word in a red label beside the grey portrait.",
               [("dossier.year_behind", S("portrait", "year", "caption"), None), ("dossier.question_box", S("portrait", "hook", "letters"), None)],
               "replicas/r04_sikorski 2.4-5.6 s: year + caption → question box on the same portrait (one portrait ≈ 5 s, study r04 §6.1).",
               example_over={"hook": ["Accident", "or", "Sabotage?"], "letters": "WS"}, preview_t=[0.8, 2.2, 3.6, 5.0]))
T.append(combo("gallery.x_leak_print", "r01: real photos cut through film-burn light leaks → the last one shrinks into a framed print on the wall",
               "A quick run through the photos of an era that ends on one image kept: real photos cut through orange / pink light leaks, then the key picture shrinks into a framed print on a gallery wall with its label.",
               [("gallery.leak_montage", S("photos"), None), ("gallery.print_out", {"picture": "picture", "label": "label"}, None)],
               "replicas/r01_bombs 20-29 s: the leak montage (cuts hidden in light) → print_out (the world becomes evidence).",
               docs={"picture": "the photo that becomes the framed print (often the last of the montage)"}, preview_t=[0.8, 2.4, 4.4, 5.8]))
T.append(combo("meta.x_quote_counter", "s01: a sentence lands word by word in serif caps over the darkened photo → big digits tick up to the number",
               "A claim and its number: the sentence lands word by word in Trajan-like caps over a darkened real photo, then a hard cut to big glowing digits ticking up honestly to the number with silhouettes behind.",
               [("meta.serif_quote", S("photo", "key", "rest"), None), ("meta.counter", {"number": "number", "plate": "plate"}, None)],
               "sam15 / s01: serif_quote → counter (text 3× in 40 s, counters honest and linear — study s01 §6).",
               docs={"plate": "the photo behind the counter (blurred dark)"}, preview_t=[1.0, 3.0, 4.4, 5.9]))
T.append(combo("faces.x_hero_fan", "r12 → r15: the hero rises in front of the colour-washed set → three cards with the people behind them fly out",
               "A person and the circle around them: the hero rises in front of the accent-washed set under a big light with the name, then a hard cut and three glowing cards with the real portraits of their backers fly out from behind them.",
               [("faces.backlit_hero", S("person", "set", "name", "kicker"), None), ("faces.card_fan", S("person", "set", "portraits"), None)],
               "replicas/theranos r12 14.6 s (the hero) → r15 2.2 s (the fan) on the same set and the same cut-out.",
               preview_t=[0.6, 2.4, 4.2, 5.8]))

T.append(combo("dossier.x_glitch_year", "r04: a corrupted-file glitch snaps onto the face → the year pops huge beside it, a red caption types",
               "A person and the year everything changed: slivers tremble and a 4-frame corrupted-file cut snaps onto the real portrait, then the year pops in huge grey digits beside the face with a red caption.",
               [("dossier.glitch_reframe", {"photo": "portrait"}, None), ("dossier.year_behind", S("portrait", "year", "caption"), None)],
               "replicas/r04_sikorski: glitch cuts reframe ONE asset (study r04 §6.6), then the year — the same portrait in both parts.",
               preview_t=[0.5, 1.6, 3.0, 4.2]))
T.append(combo("meta.x_face_web", "s01: the person rises big in front of the blurred picture → the web card with the line in soft caps",
               "A person and what was written about them: their colour cut-out rises big in front of a blurred real picture (optional LED glitch), then a hard cut to the darkened web picture nearly filling the frame with the line over it.",
               [("meta.face_rise", S("person", "plate"), None), ("meta.web_card", S("photo", "lines", "caption"), None)],
               "sam15 / s01: face_rise → web_card (texture change = meaning change, study s01 §6).", preview_t=[0.8, 2.2, 3.6, 5.2]))
T.append(combo("cobra.x_place_date", "r06: the same person moves to a new place (swap) → the date types over the new world",
               "A person moves (to a new city, a new posting): the backplate swaps behind them with the place name, then the date types in over the new world as the camera keeps drifting.",
               [("cobra.place_swap", S("person", "place_a", "place_b", "place_name"), None),
                ("cobra.date_stamp", {"person": "person", "place": "place_b", "date": "date"}, None)],
               "replicas/r06_oswald: place_swap (the place name) → date_stamp on the new plate (one world after the swap, one date).",
               preview_t=[0.8, 2.4, 4.2, 5.4]))

write_family("combos", T)
