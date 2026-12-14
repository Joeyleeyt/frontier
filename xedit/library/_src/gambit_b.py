"""GAMBIT templates, part B: the grey-paper world — when/where sandwiches, shrines, persons, quotes, calendar, countdown, lists."""
from gbcommon import *

T = []
PAPER_COLORS = ["{brand:ground|lighten:0.58}", "{brand:ground|lighten:0.27}", "{brand:ground}", "{brand:ground|darken:0.33}"]


def paper_layer(id="paper"):
    """The grey paper ground of the posters that carry no ground of their own (a left-to-right gradient, fibres, specks)."""
    return {"id": id, "kind": "procedural", "gen": "gb_paper", "w": 1920, "h": 1080, "fit": "cover", "x": 0, "y": 0, "z": 1, "opaque": True, "in": "=t0", "out": END,
            "order": 0, "tags": ["plate"], "dof": False, "seed": id, "colors": PAPER_COLORS}


# 8 ─ year behind a landmark ──────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.year_landmark", "family": "gambit", "title": "When and where: a giant year behind a landmark",
 "use_when": "Establishing the year and the place of a scene: a torn blue banner unrolls on grey paper, a giant black year focuses in digit by digit BEHIND a grayscale landmark whose top piece rises into place, a typewriter location tag types.",
 "slots": {
  "year": {"type": "text", "required": True, "max_chars": 6, "doc": "the year or a short number ('1962')"},
  "location": {"type": "place_name", "required": True, "doc": "the place as it should be typed ('Washington D.C.')"},
  "landmark": obj("a WIDE cut-out of the landmark (a building, a skyline); the library prints it grayscale", ph=754, pw=1650),
  "top": obj("optional: the top piece of the landmark (a dome, a flag, a spire) that rises into place — set top_x / top_y for where it sits", ph=274, required=False)},
 "options": {"base_w": {"type": "number", "min": 0.4, "max": 1.0, "default": 0.86, "doc": "landmark width in frame widths"},
             "base_top": {"type": "number", "min": 0.25, "max": 0.8, "default": 0.565, "doc": "y of the landmark's top edge (frame heights)"},
             "top_x": {"type": "number", "min": 0.0, "max": 1.0, "default": 0.3743, "doc": "where the top piece sits: x, in landmark widths"},
             "top_y": {"type": "number", "min": -1.0, "max": 0.3, "default": -0.3469, "doc": "where the top piece sits: y relative to the landmark's top, in landmark heights"}},
 "dur": [3.8, 5.6], "dur_default": 4.4,
 "expand": {"skills": look() + [
  gb("year_landmark_card", 0, "=dur", year="{slot:year}", location="{slot:location.upper}", base="{slot:landmark}", top="{slot:top}", top_off=["=opt_top_x", "=opt_top_y"],
     base_w="=opt_base_w", base_top="=opt_base_top")]},
 "spec": SPEC,
 "example": {"year": "1962", "location": "Washington D.C.", "landmark": f"{A}/props/wh_base__gambit.png", "top": f"{A}/props/wh_flag__gambit.png"},
 "preview_t": [0.9, 1.9, 3.6],
 "notes": "Study 9.5 P2 SANDWICH (r07 3.88-5.7 s): grey paper, a Klein-blue torn strip unrolls from the left to a wide tilted banner (a new tear on the moving edge every pose), the year's digits focus in one by one (blurred oversized grey ghost -> sharp near-black, multiplied) BEHIND the grayscale landmark, the landmark's top piece rises 12 % of the frame, 'WASHINGTON D.C.' types on a dark label box, a 4 %/s push."})

# 9 ─ year + punch-in + caption ────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.year_tilt", "family": "gambit", "title": "When and where, then punch in and tilt up the landmark",
 "use_when": "The sandwich with its second beat: after the year card holds, a jump cut punches in 1.8x on the landmark, a fast tilt up smears and decelerates while a two-line typewriter caption types in the left third, then a smear exit.",
 "slots": {
  "year": {"type": "text", "required": True, "max_chars": 6, "doc": "the year ('1962')"},
  "location": {"type": "place_name", "required": True, "doc": "the place ('Washington D.C.')"},
  "landmark": obj("a WIDE cut-out of the landmark; the library prints it grayscale", ph=754, pw=1650),
  "top": obj("optional: the top piece of the landmark (set top_x / top_y)", ph=274, required=False),
  "caption": {"type": "text_lines", "required": True, "min": 1, "max": 2, "max_chars": 18, "doc": "the one typed sentence, 1-2 lines ('The Decisions / Were Made here')"}},
 "options": {"base_w": {"type": "number", "min": 0.4, "max": 1.0, "default": 0.86}, "base_top": {"type": "number", "min": 0.25, "max": 0.8, "default": 0.565},
             "top_x": {"type": "number", "min": 0.0, "max": 1.0, "default": 0.3743}, "top_y": {"type": "number", "min": -1.0, "max": 0.3, "default": -0.3469}},
 "dur": [4.6, 6.4], "dur_default": 5.2,
 "expand": {"skills": look() + [
  gb("year_landmark_card", 0, "=dur", year="{slot:year}", location="{slot:location.upper}", base="{slot:landmark}", top="{slot:top}", top_off=["=opt_top_x", "=opt_top_y"],
     base_w="=opt_base_w", base_top="=opt_base_top", push_at=1.1, push_until=1.85, tag_until=1.95),
  gb("punch_in_tilt_up", 1.95, "=dur-1.95", id="punch"),
  gb("typewriter_smear_reveal", 2.4, "=dur-2.4", id="caption", lines="{slot:caption}", space="screen", u=0.06, v=0.40, cap_h=0.04, cps=50, box=False, weight=400, font=TEXT, line_gap=0.13),
  fx("smear", "=dur-0.22", 0.2, px=40, dir=[1, 0])]},
 "spec": SPEC,
 "example": {"year": "1962", "location": "Washington D.C.", "landmark": f"{A}/props/wh_base__gambit.png", "top": f"{A}/props/wh_flag__gambit.png", "caption": ["The Decisions", "Were Made here"]},
 "preview_t": [1.2, 2.7, 3.9],
 "notes": "Study r07 5.71-7.8 s: the same poster at 1.8x on the landmark (a jump cut), a fast tilt up that decelerates (expo; here cubic), heavy vertical motion blur for 0.4 s, the caption in Courier Prime Regular at 50 chars/s in the left third, then a 0-40 px smear + 3 % zoom before the next cut."})

# 10 ─ year + a person in front ────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.year_person", "family": "gambit", "title": "A year and a person in front of it",
 "use_when": "A person's entrance in time: the blue banner unrolls, the giant year focuses in behind a grayscale cut-out who rises in front of it, a typewriter name tag types bottom-left.",
 "slots": {
  "year": {"type": "text", "required": True, "max_chars": 6, "doc": "the year ('1961')"},
  "person": person("a real photograph cut-out of the person, waist-up or bust", ph=860),
  "name": {"type": "text", "required": True, "max_chars": 24, "doc": "the name tag ('NIKITA KHRUSHCHEV')"},
  "role": {"type": "text", "max_chars": 28, "doc": "optional second tag line ('Soviet Premier')"}},
 "dur": [3.2, 4.8], "dur_default": 3.8,
 "expand": {"skills": look() + [
  fx("cut", 0, 0.1),
  gb("torn_paper_unroll", 0.1, "=dur-0.1", id="banner"),
  gb("digit_focus_in", 0.2, "=dur-0.2", id="year", text="{slot:year}", cx=0.385, height=0.50),
  fx("blur", 0.62, 0.14, id="rise_blur", n=5, span=0.9),
  gb("typewriter_smear_reveal", 0.75, "=dur-0.75", id="name", text="{slot:name.upper}", u=0.055, v=0.885, cap_h=0.04, box=True, box_keep=True, font=TEXT, space="world"),
  gb("typewriter_smear_reveal", 1.55, "=dur-1.55", id="role", text="{slot:role}", when="role", u=0.055, v=0.94, cap_h=0.026, weight=400, box=True, box_keep=True, font=TEXT, space="world")],
  "layers": [paper_layer(),
             {"id": "figure", "kind": "image", "src": "{slot:person}", "h": 880, "anchor": [0.5, 1], "x": 570, "y": 585, "z": 1, "in": "=t0", "out": END, "order": 12, "dof": False, "tags": ["subject"],
              "keys": {"dy": [["=t0+0.55", 560], ["=t0+1.05", 0, "outCubic"]]}}]},
 "spec": dict(SPEC, camera=[cam_cut(), {"t": 0.0001, "dur": 3.0, "zmul": 1.05, "ease": "linear"}]),
 "sfx": [{"t": 0.12, "sound": "paper_slap", "db": -13}, {"t": 0.55, "sound": "big_boom", "db": -9}],
 "example": {"year": "1961", "person": f"{A}/people/khr_bust.png", "name": "Nikita Khrushchev", "role": "Soviet Premier"},
 "preview_t": [0.8, 1.5, 3.0],
 "notes": "Study 9.5 P2 SANDWICH with a person instead of a landmark: the layer order is paper < banner < giant year < the grayscale person < typewriter tags; the person rises out of the bottom edge (motion-blurred, 0.5 s outCubic) with the biggest hit of the poster."})


def _ph_w(slot="photo", hmax=0.70, wmax=0.8):
    """Width (frame widths) of a torn-window photo so that it is at most `hmax` of the frame high whatever its aspect."""
    return f"min({wmax}, {hmax}*1080*{{slot:{slot}.aspect}}/1920)"


# 11 ─ a place in a torn window ───────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.place_window", "family": "gambit", "title": "A place: a photograph in a torn blue window with typed tags",
 "use_when": "Naming a place or a scene with a real photograph (a city, a base, a street): the photo is pinned in a torn Klein-blue window on grey paper, tilted -2 degrees, and typewriter tags give the place and the date.",
 "slots": {
  "photo": {"type": "photo", "required": True, "crop": "window", "print_w": 1500, "doc": "a real photograph of the place (any colour: the library prints it grayscale, contrast 1.3, inside a torn blue window)"},
  "tags": {"type": "text_lines", "required": True, "min": 1, "max": 2, "max_chars": 22, "doc": "typed on the photo: the place and the date ('KEY WEST', '14 OCT 1962')"}},
 "dur": [2.4, 4.0], "dur_default": 3.0,
 "expand": {"skills": look() + [
  gb("surveillance_crosshairs", 0, "=dur", photo="{slot:photo}", targets=[], plane="", tags="{slot:tags}", tag_at=0.6, push=0.03, v=0.47,
     w="=" + _ph_w(), tag_pos=["=0.5-" + _ph_w() + "/2", "=0.47+(" + _ph_w() + "*1920/{slot:photo.aspect})/2/1080+0.06"])]},
 "spec": SPEC,
 "example": {"photo": f"{A}/places/san_cristobal_recon.jpg", "tags": ["SAN CRISTOBAL", "14 OCT 1962"]},
 "preview_t": [0.5, 1.2, 2.4],
 "notes": "Study 9.9 #23 / 9.8 #1 'Torn window': a grayscale photo inside a torn Klein-rimmed window on grey paper, tilted -2 degrees, Courier Prime Bold tags on dark label boxes typing at 32 chars/s on its top-left corner, a 2.5 %/s push."})

# 12 ─ surveillance ───────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.surveillance", "family": "gambit", "title": "Surveillance: crosshairs pop on the targets of a recon photo",
 "use_when": "Something is being watched or found (a launch site, a hideout, a convoy): an aerial / recon photograph in a torn window, red crosshairs pop on three targets one after another, tags type the place and the date and a spy plane crosses the top edge.",
 "slots": {
  "photo": {"type": "photo", "required": True, "crop": "window", "print_w": 1500, "doc": "the real aerial / recon / surveillance photograph (the library prints it grayscale in a torn window)"},
  "tags": {"type": "text_lines", "required": True, "min": 1, "max": 2, "max_chars": 22, "doc": "typed on the photo: place and date ('SAN CRISTOBAL', '14 OCT 1962')"},
  "plane": obj("optional: a real aircraft cut-out (U-2, drone) that crosses the top edge", ph=170, pw=300, required=False)},
 "options": {k: {"type": "number", "min": 0.05, "max": 0.95, "default": d, "doc": doc} for k, d, doc in (
   ("t1x", 0.224, "target 1: x on the photo (0-1)"), ("t1y", 0.894, "target 1: y"), ("t2x", 0.332, "target 2: x"), ("t2y", 0.618, "target 2: y"), ("t3x", 0.585, "target 3: x"), ("t3y", 0.85, "target 3: y"))},
 "dur": [3.0, 4.6], "dur_default": 3.6,
 "expand": {"skills": look() + [
  gb("surveillance_crosshairs", 0, "=dur", photo="{slot:photo}", plane="{slot:plane}", tags="{slot:tags}", w="=" + _ph_w(), push=0.025, v=0.47, plane_v=0.07,
     targets=[["=opt_t1x", "=opt_t1y"], ["=opt_t2x", "=opt_t2y"], ["=opt_t3x", "=opt_t3y"]], target_at=[0.9, 1.08, 1.24], tag_at=1.15, plane_at=[0.05, 1.45],
     tag_pos=["=0.5-" + _ph_w() + "/2", "=0.47+(" + _ph_w() + "*1920/{slot:photo.aspect})/2/1080+0.06"])]},
 "spec": SPEC,
 "example": {"photo": f"{A}/places/san_cristobal_recon.jpg", "tags": ["SAN CRISTOBAL", "14 OCT 1962"], "plane": f"{A}/props/u2_flight.png"},
 "preview_t": [1.0, 1.5, 3.0],
 "notes": "Study 9.9 #23 'Surveillance': red crosshairs (ring, inner ring, four ticks, dot) pop at scale 1.8 -> 1 in two poses on the targets, 0.17 s apart, a shutter click each; the tags type after the third; the spy plane (never mirrored: it carries markings) crosses the top edge in 1.4 s. The director picks the target coordinates by looking at the photo."})

# 13 ─ the shrine: arsenal ────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.shrine_arsenal", "family": "gambit", "title": "Shrine: a person rises between mirrored weapons",
 "use_when": "Power, threat, escalation or an arms race: mirrored tanks / missiles at the sides and mirrored aircraft on top flank a torn blue window, spread slowly apart, and the commander rises out of the window.",
 "slots": {
  "person": person("the commander: a real photograph cut-out, waist-up", ph=580),
  "prop_side": obj("a weapon or vehicle in side view, pointing RIGHT (it is mirrored for the other side)", ph=230, pw=540),
  "prop_top": obj("optional: an aircraft / second weapon in side view, pointing right, for the top row", ph=130, pw=420, required=False),
  "tag": {"type": "text", "max_chars": 24, "doc": "optional typed tag bottom-left ('SOVIET UNION')"}},
 "dur": [2.4, 3.8], "dur_default": 3.0,
 "expand": {"skills": look() + [
  gb("mirror_arsenal_spread", 0, "=dur", subject="{slot:person}", tag="{slot:tag.upper}",
     props=[{"src": "{slot:prop_side}", "w": "=min(0.28, 0.1575*{slot:prop_side.aspect})", "v": 0.63, "nose": 0.12},
            {"$if": "prop_top", "then": {"src": "{slot:prop_top}", "w": "=min(0.24, 0.1*{slot:prop_top.aspect})", "v": 0.15, "nose": 0.16}}])]},
 "spec": SPEC,
 "example": {"person": f"{A}/people/khr_bust.png", "prop_side": f"{A}/props/r12.png", "prop_top": f"{A}/props/u2a_side.png", "tag": "Soviet Union"},
 "preview_t": [0.7, 1.4, 2.7],
 "notes": "Study 9.5 P3 SHRINE (r07 7.8-10 s): grey paper, a torn Klein window centred (x 0.30-0.70), mirrored props behind it spreading apart 0.12 W in 2 s (the left copy flipped so both point outward), the waist-up person rises 0.62 of the window height out of its bottom edge (masked by it, the torn rim over the cut) with the biggest hit of the poster; a rumble under it."})

# 14 ─ the shrine: money ──────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.shrine_money", "family": "gambit", "title": "Shrine: the owner between mirrored stacks of money",
 "use_when": "Wealth, bribes, funding or a fortune: mirrored banknotes / coins / gold at the sides and on top flank a torn blue window, the owner rises out of it and the amount types in the corner.",
 "slots": {
  "person": person("the owner: a real photograph cut-out, waist-up", ph=580),
  "money": obj("banknotes / a stack of cash / gold bars cut out (any side: it is mirrored)", ph=240, pw=480),
  "amount": {"type": "number", "required": True, "doc": "the amount as it should read ('$4.5 billion')"}},
 "dur": [2.4, 3.8], "dur_default": 3.0,
 "expand": {"skills": look() + [
  gb("mirror_arsenal_spread", 0, "=dur", subject="{slot:person}", tag="{slot:amount.text}",
     props=[{"src": "{slot:money}", "w": "=min(0.24, 0.16*{slot:money.aspect})", "v": 0.66, "nose": 0.1, "points_left": True},
            {"src": "{slot:money}", "w": "=min(0.20, 0.12*{slot:money.aspect})", "v": 0.2, "nose": 0.16, "points_left": True}])]},
 "spec": SPEC,
 "example": {"person": f"{A}/people/khr_bust.png", "money": "assets/props/rubles.png", "amount": {"value": 4.5, "prefix": "$", "suffix": " billion"}},
 "preview_t": [0.7, 1.4, 2.7],
 "notes": "Study 9.9 #18 'Money': the P3 shrine with banknote stacks instead of weapons (mirrored, spreading) and the amount typed bottom-left on the dark label box."})

# 15 ─ the shrine: the fall ───────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.shrine_fall", "family": "gambit", "title": "The fall: the commander sinks out of his window, the weapons slide away",
 "use_when": "A downfall, a purge, a resignation or a defeat: the same shrine already in place — the person sinks down out of the torn window (motion-blurred), the mirrored props slide off the frame and a typed tag marks the end.",
 "slots": {
  "person": person("the fallen: a real photograph cut-out, waist-up", ph=580),
  "prop_side": obj("a weapon / vehicle / symbol of his power in side view, pointing RIGHT", ph=230, pw=540),
  "tag": {"type": "text", "max_chars": 24, "doc": "optional typed tag ('REMOVED', 'ARRESTED 1953')"}},
 "dur": [2.8, 4.2], "dur_default": 3.4,
 "expand": {"skills": look() + [
  gb("mirror_arsenal_spread", 0, "=dur", mode="sink", sink_at=0.9, exit_at=1.7, subject="{slot:person}", tag="{slot:tag.upper}", tag_at=1.9,
     props=[{"src": "{slot:prop_side}", "w": "=min(0.28, 0.1575*{slot:prop_side.aspect})", "v": 0.63, "nose": 0.12}])]},
 "spec": SPEC,
 "example": {"person": f"{A}/people/khr_bust.png", "prop_side": f"{A}/props/r12.png", "tag": "Removed 1964"},
 "preview_t": [0.7, 1.5, 2.9],
 "notes": "Study 9.9 #15 'The fall' on the shrine: everything starts in place (props already spread, the person in the window), the person sinks 0.65 of the window height (inCubic, blurred), the props slide out 0.75 W (inCubic) and the tag types on the empty window. Rumble + reverse whoosh."})

# 16 ─ a person intro ─────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.person_intro", "family": "gambit", "title": "Person intro: a bust in the torn window, name tag, mirrored props",
 "use_when": "Introducing a person: a head-and-shoulders cut-out rises in the central torn blue window on grey paper, two mirrored attribute props (microphones, flags, medals) flank it and the name types bottom-left on a dark label box.",
 "slots": {
  "person": person("a real photograph cut-out of the person, head and shoulders", ph=640),
  "name": {"type": "text", "required": True, "max_chars": 26, "doc": "the name ('JOHN F. KENNEDY')"},
  "role": {"type": "text", "max_chars": 30, "doc": "optional second line ('35th President')"},
  "prop": {"type": "cutout_object", "crop": "none", "default": f"{A}/kit/mic.png", "doc": "optional attribute prop that flanks the window (mirrored); default = a microphone stand. Any cut-out: a flag, a medal, a gavel"}},
 "dur": [2.6, 4.0], "dur_default": 3.2,
 "expand": {"skills": look() + [
  gb("gb_person_intro", 0, "=dur", subject="{slot:person}", name="{slot:name.upper}", role="{slot:role}", prop="{slot:prop}")]},
 "spec": SPEC,
 "example": {"person": f"{A}/people/jfk_waist.png", "name": "John F. Kennedy", "role": "35th President"},
 "preview_t": [0.8, 1.6, 2.9],
 "notes": "Study 9.9 #3 'Person intro': a torn Klein window x 0.31-0.69 on grey paper, the grayscale person rises 0.62 of the window height out of its bottom edge, two mirrored attribute props flank it (screen-print outline), the name types bottom-left (Courier Prime Bold on a dark box) and the role under it."})


# 17 ─ a quote ───────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.quote", "family": "gambit", "title": "Quote: typewriter lines on a blue banner, the speaker in a torn circle",
 "use_when": "A documented quote: the lines type on a torn Klein-blue banner in the left part, the speaker stands in a small torn blue circle on the right, the key words are re-set big in red Anton and the source types small.",
 "slots": {
  "quote": {"type": "quote", "required": True, "lines": 4, "max_chars": 26, "doc": "the quote: a string or {text, by, date, key: [the words to re-set in red]}"},
  "speaker": person("the speaker: a real photograph cut-out, face visible (head and shoulders go in a torn blue circle)", circle=True, required=False)},
 "dur": [3.0, 4.8], "dur_default": 3.6,
 "expand": {"skills": look() + [
  gb("gb_quote", 0, "=dur", lines="{slot:quote.lines}", key="{slot:quote.key.joined}", source="{slot:quote.attribution}", circle="{slot:speaker}", key_at=2.0)]},
 "spec": SPEC,
 "example": {"quote": {"text": "We will not prematurely or unnecessarily risk the costs of worldwide nuclear war", "by": "JFK", "date": "22 OCT 1962", "key": ["NUCLEAR WAR"]},
             "speaker": f"{A}/people/jfk_waist.png"},
 "preview_t": [0.7, 1.7, 3.2],
 "notes": "Study 9.9 #6 'Quote': Cutive-style typewriter lines (Courier Prime Regular, 46 chars/s) on a torn Klein banner, the speaker's grayscale face in a small torn blue circle (right), the key words re-set in red Anton at the bottom, the source small on a dark box."})

# 18 ─ calendar ──────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.calendar", "family": "gambit", "title": "Calendar page: the day number, then the page tears away to the next day",
 "use_when": "A date that matters ('16 October 1962', then '28 October'): a tear-off calendar page on grey paper with a Klein header, the month types in Courier, the day number focuses in; the page tears off to reveal the day that ends the story.",
 "slots": {
  "month": {"type": "text", "required": True, "max_chars": 18, "doc": "month and year as typed on the header ('OCTOBER 1962')"},
  "day": {"type": "text", "required": True, "max_chars": 2, "doc": "the first day number ('16')"},
  "day2": {"type": "text", "max_chars": 2, "doc": "the day the page tears away to ('28')"}},
 "dur": [2.6, 4.0], "dur_default": 3.0,
 "expand": {"skills": look() + [gb("gb_date_card", 0, "=dur", month="{slot:month.upper}", day="{slot:day}", day2={"$if": "day2", "then": "{slot:day2}", "else": "{slot:day}"}, tear_at="=dur*0.57")]},
 "spec": SPEC,
 "example": {"month": "October 1962", "day": "16", "day2": "28"},
 "preview_t": [0.6, 1.5, 2.6],
 "notes": "Study 9.9 #2 'Date card': a grey torn calendar page (Klein header band with seven binding holes) on grey paper, the month types (Courier Prime Bold, 34 chars/s), the day number focuses in from a blurred ghost, then the page tears away up and left (inCubic, rotating -14 degrees) onto the second day."})

# 19 ─ countdown ─────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.countdown", "family": "gambit", "title": "Countdown: a slammed blue sheet, the number replaced on its slot",
 "use_when": "A countdown or a day-by-day count (13 days, 6 hours, 5 rounds): a full-frame blue sheet slams in, every number is replaced on the same slot by a blurred ghost that resolves to a sharp numeral, typed dates change below.",
 "slots": {
  "digits": {"type": "text_lines", "required": True, "min": 2, "max": 8, "max_chars": 2, "split": "none", "doc": "the numbers in the order they appear ('6', '5', '4' …)"},
  "dates": {"type": "text_lines", "max": 8, "max_chars": 12, "split": "none", "doc": "optional: the label typed under each number ('OCT 22', 'OCT 23' …), same count"}},
 "dur": [2.2, 4.4], "dur_default": 2.6,
 "expand": {"skills": look() + [gb("countdown_digits", 0, "=dur", digits="{slot:digits}", dates="{slot:dates}", per="=max(0.22, (dur-0.45)/max(1,len_digits))")]},
 "spec": SPEC,
 "example": {"digits": ["6", "5", "4", "3", "2", "1"], "dates": ["OCT 22", "OCT 23", "OCT 24", "OCT 25", "OCT 26", "OCT 27"]},
 "preview_t": [0.5, 1.4, 2.4],
 "notes": "Study 9.9 #21 'Countdown': the Klein sheet slams in over two poses (scale 1.22 -> 1, a shake on impact), the first digit is printed on the flying sheet, then each digit is replaced on its slot: a blurred oversized ghost -> sharp near-black numeral inside 3 poses, held; typewriter dates change below; ticks and a heartbeat under it."})

# 20 ─ redaction memo ─────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.redaction_memo", "family": "gambit", "title": "Classified memo: bars strike out every word but one",
 "use_when": "A secret or a deal (a classified order, a withdrawal, a payment): a plain typed sheet on grey paper, black redaction bars wipe across the words one by one, one word stays and turns red; the speaker sits in a small torn blue circle.",
 "slots": {
  "lines": {"type": "text_lines", "required": True, "min": 2, "max": 4, "max_chars": 20, "split": "none", "doc": "the typed lines of the sheet (a plain graphic — never a fake letterhead or seal)"},
  "keep_word": {"type": "text", "required": True, "max_chars": 20, "doc": "the one word that is NOT struck out and turns red (it must occur in the lines)"},
  "speaker": person("optional: who is speaking / who signed it (head and shoulders go in a torn blue circle)", circle=True, required=False)},
 "dur": [3.0, 4.6], "dur_default": 3.6,
 "expand": {"skills": look() + [
  {"skill": "lib_gb_memo", "id": "memo", "t": 0, "dur": "=dur", "params": {"lines": "{slot:lines}", "keep_word": "{slot:keep_word}", "circle": "{slot:speaker}", "brand": BRAND, "first_bar": 1.5, "bar_step": 0.3,
     "line_pos": [0.095, 0.34], "cap_h": 0.04}}]},
 "spec": SPEC,
 "example": {"lines": ["MISSILES IN TURKEY", "TO BE WITHDRAWN", "APRIL 1963"], "keep_word": "TURKEY", "speaker": f"{A}/people/jfk_waist.png"},
 "preview_t": [0.9, 2.1, 3.3],
 "notes": "Study 9.9 #14 'Classified / redaction': a plain typed sheet (a graphic, not a record: no letterhead, seal or signature), typed at 26 chars/s; black bars wipe across the words step by step (0.3 s each, a marker squeak), the one word that stays pops red (scale 1.35 -> 1); the speaker rises into a torn blue circle."})

# 21 ─ chapter slam ──────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.chapter_slam", "family": "gambit", "title": "Chapter break: a blue sheet slams in, a huge number, a white title",
 "use_when": "A chapter or part break (CHAPTER 2, DAY 7, ROUND 3): a full-frame torn Klein-blue sheet slams in over two poses, the frame shakes, a huge chapter number focuses in and the chapter title pops under it.",
 "slots": {
  "number": {"type": "text", "required": True, "max_chars": 3, "doc": "the chapter / day number ('02')"},
  "title": {"type": "text", "required": True, "max_chars": 20, "doc": "the chapter title (1-3 words)"}},
 "dur": [2.2, 3.4], "dur_default": 2.6,
 "expand": {"skills": look() + [
  gb("paper_slam", 0, "=dur"),
  gb("digit_focus_in", 0.55, "=dur-0.55", id="number", text="{slot:number}", cx=0.5, cy=0.39, height=0.5, color="{brand:ink}", blend="source-over", order=60),
  gb("letter_pop_rise", 1.15, "=dur-1.15", id="title", text="{slot:title}", cap_top=0.68, cap_h=0.13, color="#E8E8E8", max_w=0.84, order=62)]},
 "spec": SPEC,
 "example": {"number": "02", "title": "THE MISSILES"},
 "preview_t": [0.4, 1.2, 2.2],
 "notes": "Study 9.7 'paper_slam' + 9.9 #13 'Chapter break': a torn Klein sheet (1.16 x 1.22 of the frame) flies in tilted and big -> flat in two poses, a 2-step shake + slam + sub boom on the landing, the chapter number in black Anton focuses in digit by digit, the title in off-white Anton pops letter by letter with the dark-red hard shadow."})

# 22 ─ two worlds ────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.two_worlds", "family": "gambit", "title": "Two worlds: blue stage vs grey paper, a leader rises on each side",
 "use_when": "Two sides, two capitals, two camps: the frame splits at a torn white seam — a blue stage on the left, grey paper on the right — and each leader rises on his side under a typewriter place tag.",
 "slots": {
  "left": person("the left leader: a real photograph cut-out, bust or waist-up", ph=840),
  "right": person("the right leader", ph=840),
  "place_left": {"type": "place_name", "required": True, "doc": "the left place ('Moscow')"},
  "place_right": {"type": "place_name", "required": True, "doc": "the right place ('Washington')"}},
 "dur": [3.0, 4.4], "dur_default": 3.4,
 "expand": {"skills": look() + [gb("gb_two_worlds", 0, "=dur", left="{slot:left}", right="{slot:right}", left_tag="{slot:place_left.upper}", right_tag="{slot:place_right.upper}")]},
 "spec": SPEC,
 "example": {"left": f"{A}/people/khr_bust.png", "right": f"{A}/people/jfk_waist.png", "place_left": "Moscow", "place_right": "Washington"},
 "preview_t": [0.7, 1.6, 2.8],
 "notes": "Study 9.9 #25 'Two worlds split': the left half is the blue stage (side A), the right half grey paper (side B), a torn off-white seam between; each leader rises 0.8 H out of the bottom (blurred, with the big hit) on his side, place tags type at the top of each half."})

# 23 ─ escalation meter ──────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.escalation", "family": "gambit", "title": "Escalation meter: a blue thermometer grows behind the leader",
 "use_when": "Rising tension in steps (alert levels, ultimatums, casualties, prices): a vertical torn blue strip grows upward behind the person like a thermometer and a red tick label pops at each level it passes.",
 "slots": {
  "person": person("the person the meter is about: a real photograph cut-out, waist-up", ph=670),
  "levels": {"type": "text_lines", "required": True, "min": 2, "max": 4, "max_chars": 14, "split": "none", "doc": "the levels from low to high ('DEFCON 4', 'DEFCON 3', 'DEFCON 2')"}},
 "dur": [3.0, 4.4], "dur_default": 3.4,
 "expand": {"skills": look() + [gb("gb_escalation_meter", 0, "=dur", subject="{slot:person}",
                                  levels={"$map": "levels", "each": ["{item}", "=0.60-0.46*i/max(1,n-1)"]}, grow_dur="=dur*0.55")]},
 "spec": SPEC,
 "example": {"person": f"{A}/people/jfk_waist.png", "levels": ["DEFCON 4", "DEFCON 3", "DEFCON 2"]},
 "preview_t": [0.9, 1.8, 3.0],
 "notes": "Study 9.9 #22 'Escalation meter': a torn blue strip grows upward behind the person in nine stepped jumps (outCubic), each red Anton label pops with a red tick the moment the strip passes its height; the person stands in front, grayscale and printed."})

# 24 ─ timeline chips ────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.timeline", "family": "gambit", "title": "Timeline: dated blue chips slide past on grey paper",
 "use_when": "A sequence of dated events (14 Oct, 16 Oct, 22 Oct, 28 Oct): a row of torn blue chips with Anton dates and a grayscale photo above each; the camera slides along on twos and every chip punches in as it reaches the centre.",
 "slots": {
  "dates": {"type": "text_lines", "required": True, "min": 3, "max": 5, "max_chars": 9, "split": "none", "doc": "the dates in order ('OCT 14', 'OCT 16' …)"},
  "photos": {"type": "photo", "required": True, "multiple": True, "min": 3, "max": 5, "tone": "gambit", "print_h": 367, "doc": "one real photograph per date, same order (the library prints them grayscale with an ink outline)"}},
 "dur": [3.0, 5.2], "dur_default": 3.8,
 "expand": {"skills": look() + [gb("gb_timeline_chips", 0, "=dur", items={"$map": "dates", "each": {"date": "{item}", "photo": "{slot:photos.@i}"}}, spacing=0.42, slide_at=0.25)]},
 "spec": SPEC,
 "example": {"dates": ["OCT 14", "OCT 22", "OCT 28"], "photos": [f"{A}/places/san_cristobal_recon.jpg", f"{A}/frames/f_20.jpg", f"{A}/frames/f_05.jpg"]},
 "preview_t": [0.5, 1.5, 3.0],
 "notes": "Study 9.9 #12 'Timeline': torn Klein chips (alternating +-1.5 degrees) with off-white Anton dates on a black rule, a grayscale printed photo pinned above each; the camera slides along on twos (smooth), each chip punches 1.0 -> 1.14 -> 1.04 as it passes the centre."})
