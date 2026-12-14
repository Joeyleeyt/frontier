"""library/PLAYBOOK.md + library/playbook.json — how to cut a documentary out of the library: the beat taxonomy, the ranked
templates per beat and look group, durations, transitions in / out and the sound grammar of each beat (every rule cites the
study / replica it comes from: frontier_refs/xedit/study/<id>/STUDY.md, replicas/<id>), the creativity rules and the speed
rules. playbook.json is the small machine-readable copy the director reads (ids, beats, ranks, durations, transitions).
    python3 xedit/library/_src/playbook.py        (validates every id against the library; prints what it dropped)
"""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from lib2common import LIB                                           # noqa: E402
from xedit.library import expand as lib                             # noqa: E402
from tags import LOOK_GROUPS, FAMILY_LOOKS, OVERRIDE                 # noqa: E402

LOOKS = list(LOOK_GROUPS)
# beat → {doc, dur, in, out, sound, cite, rank: {look: [ids best first]}}
BEATS = {
    "hook": {
        "doc": "cold open: the first 3-12 s — open by revealing (pull out of a detail, build the set), never on a title card",
        "dur": [3.0, 12.0], "in": ["first frame already moving (whip entry half, rack-in)"], "out": ["whip_blur_cut on the fastest frame", "punch out wide before the next world"],
        "sound": "airy whoosh, a silence 0.3-0.5 s, then a DROP + boom on the first reveal; riser into the cut (r04 §6.4, r01)",
        "cite": ["r01 §6.1", "r04 §6.2", "r05 §6.1", "rule 13"],
        "rank": {"dark-archival": ["dossier.x_r04_teaser", "casefile.x_case_open", "dossier.x_year_question", "dossier.detail_reveal", "dossier.fracture_hook", "intel.x_case_intro", "heads.verdict_triptych"],
                 "diorama": ["cobra.x_online_origin", "faces.x_hero_fan", "faces.backlit_hero", "cobra.iris_flashback", "cobra.x_person_open"],
                 "painted": ["showcase.x_cold_open", "gallery.x_number_portal", "ember.x_date_person", "showcase.cold_open", "gallery.roofline_number"],
                 "paper-collage": ["heads.verdict_triptych", "gambit.x_when_who", "casefile.x_case_open", "dossier.x_r05_teaser"],
                 "flat-graphic": ["blueprint.title_hero", "blueprint.title_card", "blueprint.year_hero"],
                 "page": ["pages.x_day_of", "pages.date_headline", "pages.x_profile_open", "pages.date_portrait_open"],
                 "screen-digital": ["meta.x_list_face_glitch", "meta.x_card_phone_money", "cobra.x_online_origin"]}},
    "person_intro": {
        "doc": "a person is named for the first time: the real face, the name built beside it (never on it), one line of who they are",
        "dur": [2.4, 4.6], "in": ["hard cut on the name", "rise from the bottom (no overshoot)"], "out": ["punch-in on the face", "whip to the next person"],
        "sound": "riser into the rise, a pop / soft impact as they land, a shimmer per name word (r06 GR6, s01 §6)",
        "cite": ["r06 GR2", "r13 §6", "s01 §6", "rule 19", "rule 21"],
        "rank": {"dark-archival": ["intel.curl_print", "dossier.x_glitch_year", "dossier.detail_reveal", "dossier.year_behind", "intel.manila_dossier", "roster.hero_name"],
                 "diorama": ["cobra.intro_name_date", "faces.backlit_hero", "cobra.name_cascade", "cobra.x_person_open", "faces.whip_pair"],
                 "painted": ["ember.person_intro", "showcase.named_tags", "ember.portrait_title", "ember.caption_scene"],
                 "paper-collage": ["gambit.person_intro", "intel.name_poster", "gambit.year_person"],
                 "flat-graphic": ["blueprint.photo_tag_hero"],
                 "page": ["pages.portrait_reveal", "pages.date_portrait_open"],
                 "screen-digital": ["meta.x_face_web", "meta.face_rise", "meta.face_arrive", "roster.alias_cards"]}},
    "place": {
        "doc": "where it happens: the real place, its name typed, the camera already travelling",
        "dur": [2.2, 4.4], "in": ["occluder crossing the lens", "tilt down / stack tilt"], "out": ["occluder pan to the next place", "portal pull-back"],
        "sound": "whoosh at the occluder's peak +2 frames, a low bed; typewriter for the place tag (r01, r08 §6.2)",
        "cite": ["r01 §6.3", "r06 GR4", "r08 §6.2", "rule 5"],
        "rank": {"dark-archival": ["intel.dateline", "casefile.photo_pull", "gallery.occluder_dolly"],
                 "diorama": ["cobra.place_card", "cobra.x_place_date", "cobra.place_swap", "faces.bg_swap", "cobra.occluder_travel"],
                 "painted": ["gallery.occluder_dolly", "ember.crane_reveal", "showcase.night_water", "gallery.stack_tilt"],
                 "paper-collage": ["gambit.place_window", "gambit.year_landmark", "gambit.surveillance"],
                 "flat-graphic": ["blueprint.map_tags", "blueprint.map_highlight", "blueprint.map_inset"],
                 "page": ["pages.photo_card"],
                 "screen-digital": ["meta.web_card"]}},
    "date_time": {
        "doc": "a date or a time anchors the beat: typed letter by letter, in its own clear band, over a moving picture",
        "dur": [1.8, 4.0], "in": ["cut into motion"], "out": ["the date blurs out as the camera dives (no fade to black)"],
        "sound": "one typewriter click per character (0.07-0.09 s), near-silence under the kicker (r02 §6.3, r03)",
        "cite": ["r02 §6.3", "ww2_pages", "rule 7"],
        "rank": {"dark-archival": ["intel.dateline", "dossier.year_behind"],
                 "diorama": ["cobra.date_stamp", "cobra.memory_glow", "cobra.chapter_turn"],
                 "painted": ["ember.date_card", "showcase.cold_open"],
                 "paper-collage": ["gambit.calendar", "gambit.year_landmark", "gambit.countdown"],
                 "flat-graphic": ["blueprint.year_hero", "blueprint.clock_time"],
                 "page": ["pages.date_headline", "pages.x_day_of"],
                 "screen-digital": ["meta.web_card"]}},
    "number": {
        "doc": "one number / stat: it counts or rises as it is SAID (honest linear count), behind a real object or person",
        "dur": [2.2, 4.4], "in": ["hit on the spoken number"], "out": ["flash / punch to the cause"],
        "sound": "riser under the count, a hit as it lands; cash sounds only for money (r01 §6.2, s01 §6)",
        "cite": ["r01 §6.2", "q01", "s01 §6", "rule 6"],
        "rank": {"dark-archival": ["intel.number_badge", "gallery.roofline_number"],
                 "diorama": ["cobra.crash_arrows", "cobra.coin_money", "cobra.x_rise_fall", "meta.counter"],
                 "painted": ["ember.number_card", "gallery.roofline_number"],
                 "paper-collage": ["gambit.number_stat", "gambit.countdown"],
                 "flat-graphic": ["blueprint.number_count", "blueprint.number_waffle", "blueprint.stat_row", "blueprint.hero_measure"],
                 "page": ["pages.number_count", "pages.progress_race"],
                 "screen-digital": ["meta.counter", "meta.x_quote_counter", "meta.neon_amount", "meta.money_burst"]}},
    "document": {
        "doc": "proof: a real document / page / record arrives physically, then is annotated (marker, stamp, stain) — graphics only point",
        "dur": [2.6, 5.0], "in": ["fly-in landing (paper swish + thump)", "punch into the scan"], "out": ["red flush / brush into the next turn"],
        "sound": "paper swish + thump on landing, SILENCE while the marker draws, a hit on the red flush (r04 §6.5)",
        "cite": ["r04 §6.5", "r14 §6", "ww2_pages", "rule 11"],
        "rank": {"dark-archival": ["dossier.front_page", "intel.stamp_file", "casefile.paint_mark", "dossier.page_stain", "intel.newspaper_flyin", "casefile.fact_block"],
                 "diorama": ["cobra.document_proof", "cobra.yt_proof"],
                 "painted": ["showcase.dossier_photo", "showcase.x_photos_facts", "showcase.page_highlight"],
                 "paper-collage": ["gambit.document_stamp", "gambit.headline_strip", "gambit.redaction_memo"],
                 "flat-graphic": ["blueprint.photo_lens"],
                 "page": ["pages.marker_read", "pages.scan_closeup", "pages.headline_brush", "pages.strike_correction"],
                 "screen-digital": ["meta.phone_reveal", "pages.post_over_page", "meta.web_card"]}},
    "quote": {
        "doc": "a documented quote: word by word, a beat behind the voice (titles lead, quotes lag), one line struck or selected",
        "dur": [2.8, 6.0], "in": ["dim the picture under it"], "out": ["dim under the quote (≥ 35 %, never black)"],
        "sound": "near-silence, one text hit per word 0.27 s apart (s01), typewriter for typed quotes",
        "cite": ["r14 §6", "s01 §6", "ww2_pages"],
        "rank": {"dark-archival": ["intel.quote_page", "dossier.decode_line"],
                 "diorama": ["ember.quote_card"],
                 "painted": ["ember.quote_card"],
                 "paper-collage": ["gambit.quote"],
                 "flat-graphic": ["gambit.quote"],
                 "page": ["pages.quote_select"],
                 "screen-digital": ["meta.serif_quote", "meta.screen_words"]}},
    "versus": {
        "doc": "conflict: two subjects across the centre (symmetry = rivalry), a line / crack between them",
        "dur": [2.8, 5.0], "in": ["both sides arrive together"], "out": ["the loser falls / is stamped"],
        "sound": "crackle on the lightning, sub-boom on the face-off (r13, r07 §6.6)",
        "cite": ["r07 §6.6", "r13 §6", "rule 16"],
        "rank": {"dark-archival": ["roster.versus_split", "roster.camps_arrows"],
                 "diorama": ["cobra.pair_intro", "faces.whip_pair"],
                 "painted": ["cobra.pair_intro", "roster.versus_split"],
                 "paper-collage": ["gambit.versus_board", "gambit.x_showdown", "gambit.versus_ring", "gambit.two_worlds", "gambit.hotline"],
                 "flat-graphic": ["gambit.two_worlds"],
                 "page": ["pages.whip_pair"],
                 "screen-digital": ["roster.versus_split"]}},
    "list": {
        "doc": "several items: ONE continuous move past them (or the same device at 0.4-0.5 s stagger), then pull back to all",
        "dur": [3.6, 9.0], "in": ["the first item lands on the first spoken one"], "out": ["pull back to the whole row / board"],
        "sound": "a whoosh per toss / flip, not word-locked; a sub pulse under (r01 §6.4, r13)",
        "cite": ["r01 §6.4", "r05", "r11", "r13", "s01", "rule 15"],
        "rank": {"dark-archival": ["dossier.polaroid_labels", "intel.polaroid_desk", "roster.polaroid_lineup", "gallery.wall_truck", "intel.bullet_facts"],
                 "diorama": ["cobra.charges_list", "cobra.flatlay_era", "faces.card_fan"],
                 "painted": ["gallery.x_print_tour", "ember.three_suspects", "showcase.photo_cascade", "gallery.x_leak_print", "gallery.leak_montage"],
                 "paper-collage": ["gambit.ranking", "gambit.timeline", "gambit.crowd_rows", "gambit.x_title_rank"],
                 "flat-graphic": ["blueprint.icon_row", "blueprint.card_stack", "blueprint.callouts"],
                 "page": ["pages.censor_scroll"],
                 "screen-digital": ["meta.polaroid_line", "meta.icon_flow"]}},
    "cause_effect": {
        "doc": "this led to that: a line / string / route draws from one thing to the next while the camera follows it",
        "dur": [3.0, 6.0], "in": ["start on the cause"], "out": ["land on the effect, punch in"],
        "sound": "electric ticks while neon draws, a whoosh on the travel (r11)",
        "cite": ["r05 §6.4", "r11 §6", "r13 string_follow_cam"],
        "rank": {"dark-archival": ["intel.network_arrows", "intel.red_strings", "dossier.x_desk_to_map", "dossier.ink_map"],
                 "diorama": ["cobra.occluder_travel", "cobra.tilt_to_desk"],
                 "painted": ["showcase.network_board", "ember.occluder_pan", "showcase.occluder_to_map"],
                 "paper-collage": ["gambit.escalation", "gambit.hotline", "roster.string_board"],
                 "flat-graphic": ["blueprint.hero_to_map", "blueprint.map_to_hero"],
                 "page": ["pages.whip_pair"],
                 "screen-digital": ["meta.icon_flow"]}},
    "turn": {
        "doc": "the turning point / reveal: a state flips on screen (swap, shatter, tear, drain, glitch) — build, silence, then the hit",
        "dur": [2.2, 5.0], "in": ["riser cut dead into 0.3-1.2 s silence"], "out": ["the new state holds and creeps"],
        "sound": "the biggest hit of the section (glass + boom on a shatter, kick enters on a colour drain) (r12, r13, r05 §6.3)",
        "cite": ["r05 §6.3", "r12 §6", "r13 §6", "rule 9", "rule 23"],
        "rank": {"dark-archival": ["dossier.tear_to_face", "intel.x_unknown_to_name", "intel.unmask", "roster.x_hero_drain", "roster.colour_drain", "dossier.vanish_decode"],
                 "diorama": ["cobra.x_rise_fall", "cobra.coin_shatter", "cobra.status_swap", "faces.card_fan"],
                 "painted": ["ember.cut_on_drop", "ember.ink_swap", "showcase.officer_swap"],
                 "paper-collage": ["gambit.shrine_fall", "gambit.token_fall", "intel.portrait_fracture"],
                 "flat-graphic": ["blueprint.hero_blast"],
                 "page": ["pages.strike_correction"],
                 "screen-digital": ["meta.glitch_cut", "meta.screen_turn"]}},
    "mystery": {
        "doc": "an open question: the unknown shown as a silhouette / withheld face / scrambled line, the question typed on an empty plate",
        "dur": [2.2, 4.6], "in": ["slow push into the empty spot"], "out": ["decode or cut on the answer"],
        "sound": "drone, decode ticks every 0.07-0.08 s only while scrambling (r05, r11)",
        "cite": ["r01 §6.6", "r04 §6.3", "r11 §6", "r09 §6.1"],
        "rank": {"dark-archival": ["dossier.question_box", "dossier.x_year_question", "intel.unknown_collage", "intel.protected_source", "intel.case_board", "dossier.decode_line"],
                 "diorama": ["cobra.mood_dim"],
                 "painted": ["showcase.unknown_card"],
                 "paper-collage": ["dossier.fracture_hook", "intel.case_board"],
                 "flat-graphic": ["blueprint.title_card"],
                 "page": ["pages.title_type"],
                 "screen-digital": ["meta.screen_words"]}},
    "aftermath": {
        "doc": "what it left behind: the verdict on the subject, the erased person, the place now — end the section on a statement",
        "dur": [2.6, 5.0], "in": ["the camera slows, longer holds that still creep"], "out": ["a statement line, dim (≥ 35 %)"],
        "sound": "shimmer 5 frames before the verdict word, a boom tail (r08 §9.10, r12)",
        "cite": ["r05 §6.6", "r08 §6.6", "r12 §6", "rule 14"],
        "rank": {"dark-archival": ["heads.print_vanish", "heads.board_vanish", "dossier.vanish_decode", "roster.red_drips"],
                 "diorama": ["cobra.x_downfall", "cobra.arrest_bars", "faces.bg_swap"],
                 "painted": ["ember.x_guilty_verdict", "ember.verdict_tear", "showcase.ink_epitaph", "gallery.ember_hold"],
                 "paper-collage": ["gambit.verdict_stamp", "gambit.board_end", "heads.board_vanish"],
                 "flat-graphic": ["blueprint.hero_blast"],
                 "page": ["pages.headline_brush"],
                 "screen-digital": ["meta.serif_quote"]}},
    "chapter": {
        "doc": "chapter break: a title world 1.6-3.4 s; sharpness goes first, then light, the next world comes up blurred and racks in (no black)",
        "dur": [1.6, 3.6], "in": ["defocus (lib2_focus out) or a slam"], "out": ["rack into the next world (lib2_focus in)"],
        "sound": "sub-boom on the slam, a riser into the next chapter (r07, r11)",
        "cite": ["r12", "r13", "s01", "rule 24"],
        "rank": {"dark-archival": ["casefile.folder_title", "intel.kicker_title", "intel.decode_photo"],
                 "diorama": ["cobra.chapter_turn", "cobra.time_jump_title"],
                 "painted": ["gallery.portal_pullback", "gallery.disc_wipe", "ember.ink_swap", "gallery.stack_tilt"],
                 "paper-collage": ["gambit.chapter_slam", "casefile.folder_title"],
                 "flat-graphic": ["blueprint.title_card"],
                 "page": ["pages.title_type"],
                 "screen-digital": ["meta.glitch_cut"]}},
    "outro": {
        "doc": "the last note: a statement, a decoded line, the quote with the picture dimmed — no end card, no logo, no fade to black",
        "dur": [3.0, 6.0], "in": ["the camera slows"], "out": ["hold on the statement, still creeping"],
        "sound": "the music resolves; one last hit on the statement word (r05 §6.6, r14)",
        "cite": ["r05 §6.6", "r11", "r14 §6", "rule 14"],
        "rank": {"dark-archival": ["dossier.vanish_decode", "showcase.case_folder", "intel.quote_page"],
                 "diorama": ["faces.backlit_hero", "cobra.memory_glow"],
                 "painted": ["showcase.ink_epitaph", "gallery.ember_hold"],
                 "paper-collage": ["gambit.board_end", "heads.print_vanish"],
                 "flat-graphic": ["blueprint.map_to_hero"],
                 "page": ["pages.quote_select"],
                 "screen-digital": ["meta.serif_quote"]}},
}
CREATIVITY = [
    ("The camera never rests: holds creep 2-8 %/s (≈ 1 % W/s on pages), long ease-out tails; nothing static for 1.5 s.", "rule 3 · r01 r06 r12 r14 s01"),
    ("Depth in every frame: a defocused foreground or occluder, the subject, a defocused plate; data behind people.", "rules 5, 21 · r01 r06 r12 s01"),
    ("Put the event ON the spoken word (±8 frames): numbers land as said, names build as said, markers lag a quote slightly.", "r14 §6 · ww2_pages · rule 7"),
    ("Escalate: each beat a little faster or bigger than the last; build with a riser, cut it dead into 0.3-1.2 s silence before the biggest reveal.", "rule 9 · r04 r05"),
    ("Never the same template twice within 90 s; never the same device (whip, punch, flip, tear) three times in a row.", "r13 one device per sentence · s01"),
    ("Vary devices, keep ONE look: one brand (fonts + 2 accents) and one look group per video; change the device, not the identity.", "rule 10, 18 · engine rules 10-15"),
    ("Footage between compositions: at least 40 % of the runtime is real footage / photos with a slow move, compositions punctuate it.", "Robin 10-15 · footage-must-match-narration"),
    ("No naked hard cut: hide it in a whip, smear, leak, glitch, defocus or an occluder; cut on the fastest frame.", "rules 1, 2 · r02 r03 r07 r10"),
    ("Real people stay real photographs; AI only for neutral plates and props; text never on plain black or a flat colour.", "rule 19 · engine rules 10-15"),
    ("Text is rare and big: the hook and the payoff; typed / built in increments, never faded in as a block.", "rule 20 · r11 r12 r13 r14 s01"),
]
SPEED = [
    "Budget = Σ cost_ms_per_frame × frames: a 10-min video at 30 fps is 18 000 frames — 60 ms/frame ≈ 18 min of rendering, 150 ms/frame ≈ 45 min.",
    "Long beats (> 5 s) take the cheapest template of the look (see `cheap` per look in playbook.json); keep the expensive ones (> 150 ms/frame) for hooks and turns.",
    "Footage ≥ 40 % of the runtime: footage frames cost the decoder, not the compositor.",
    "Prefer templates whose `needs` are free (no cut-out, no AI plate): a cut-out is $0.004 and ~10 s of waiting, an AI plate $0.03 and ~30 s.",
    "Stepped looks (shutter 1: GAMBIT / INTEL / DOSSIER / CASEFILE / HEADS) draw once per frame and repeat held poses for free — the fastest family per second of screen.",
]


def looks_of(t):
    return t.get("looks") or OVERRIDE.get(t["id"]) or FAMILY_LOOKS.get(t.get("family") or t["id"].split(".")[0], [])


def main():
    T = lib.load(refresh=True)
    dropped, off_look = [], []
    out = {"version": "2026-10-16", "looks": LOOK_GROUPS, "beats": {}, "creativity": [c for c, _ in CREATIVITY], "speed": SPEED, "cheap": {}}
    for b, d in BEATS.items():
        rank = {}
        for lk, ids in d["rank"].items():
            keep = []
            for i in ids:
                if i not in T:
                    dropped.append(i)
                    continue
                if lk not in looks_of(T[i]):
                    off_look.append(f"{b}/{lk}: {i} ({','.join(looks_of(T[i]))})")
                keep.append(i)
            rank[lk] = keep
        out["beats"][b] = {"doc": d["doc"], "dur": d["dur"], "in": d["in"], "out": d["out"], "sound": d["sound"], "cite": d["cite"], "rank": rank}
    for lk in LOOKS:                                                # the cheapest measured templates of each look (long beats)
        c = sorted((t.get("cost_ms_per_frame"), i) for i, t in T.items() if lk in looks_of(t) and t.get("cost_ms_per_frame"))
        out["cheap"][lk] = [i for _, i in c[:6]]
    (LIB / "playbook.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    md = ["# PLAYBOOK — cutting a documentary out of the XEDIT library", "",
          "Generated by `python3 xedit/library/_src/playbook.py` (machine copy: `playbook.json`). Pick ONE look group for the video "
          "(README → Look groups), then for every narration beat take the first template of its row that the slots can fill and that "
          "was not used in the last 90 s. Citations: `rN §x` = frontier_refs/xedit/study/rN/STUDY.md section, `rule N` = the "
          "cross-study rules below.", "", f"Look groups: {', '.join(f'**{k}**' for k in LOOKS)}.", ""]
    for b, d in out["beats"].items():
        md += [f"## {b.replace('_', ' ')}", "", d["doc"] + ".", "",
               f"- duration {d['dur'][0]}-{d['dur'][1]} s · in: {'; '.join(d['in'])} · out: {'; '.join(d['out'])}",
               f"- sound: {d['sound']}", f"- from: {', '.join(d['cite'])}", "", "| look | ranked templates |", "|---|---|"]
        for lk in LOOKS:
            ids = d["rank"].get(lk) or []
            md.append(f"| {lk} | {' · '.join(f'`{i}`' + ('' if lk in looks_of(T[i]) else '*') for i in ids) if ids else '—'} |")
        md.append("")
    md += ["`*` = borrowed from another look: the brand still re-skins it, but its device belongs to that look — use it when the look has nothing better.", ""]
    md += ["## Creativity rules", ""] + [f"{n}. {c} *({s})*" for n, (c, s) in enumerate(CREATIVITY, 1)] + [""]
    md += ["## Speed rules", ""] + [f"- {s}" for s in SPEED] + ["", "Cheapest measured templates per look (for long beats):", ""]
    for lk in LOOKS:
        ids = out["cheap"].get(lk) or []
        md.append(f"- **{lk}**: " + (", ".join(f"`{i}` {T[i]['cost_ms_per_frame']} ms" for i in ids) if ids else "—"))
    md += ["", "## Cross-study rules (numbered as cited above)", "",
           "1 no naked hard cut · 2 cut on the fastest frame · 3 the camera never rests · 4 wide then punch in · 5 a defocused "
           "foreground crossing the lens hides a place change · 6 the key number / name behind a cut-out · 7 text in increments on "
           "the voice · 8 every arrival has a sound, whooshes peak on velocity · 9 build and release · 10 colour rationed with "
           "meaning · 11 evidence is real · 12 one world 2-4 s with something always moving · 13 open by revealing · 14 close on a "
           "statement · 15 a list is one move · 16 conflict = symmetry · 17 ease out, no bounce · 18 one kit per style · 19 real "
           "people stay real · 20 text is rare · 21 data behind people · 22 isolate ↔ contextualise · 23 the music turns with the "
           "story · 24 chapter breaks through blur, never black (library rule).", ""]
    (LIB / "PLAYBOOK.md").write_text("\n".join(md), encoding="utf-8")
    print(f"playbook: {len(out['beats'])} beats · {sum(len(v) for d in out['beats'].values() for v in d['rank'].values())} ranked slots")
    if dropped:
        print("  dropped (not in the library):", sorted(set(dropped)))
    if off_look:
        print(f"  used outside their own looks ({len(off_look)}):", off_look[:12])


if __name__ == "__main__":
    main()
