"""PAGES family (js/skills_pages.js) → ../pages.json — commentary beats built from REAL page captures (xedit/pagecap.py):
a typed date, an S-curve travel, a round portrait the page reveals around, word-locked markers, a dry brush, a red X /
circle on a document, a number counting up in the page's own glyphs, a real photo card, a selection over a quote, an X
post over a dimmed page, whip cuts. Study: replicas/r14_mrbeast (1:1) and ww2_pages (the Pearl Harbor intro).

Page slots are `document` + `"pagecap": true`: the picture of a page captured by pagecap.py with its sidecar <file>.json.
Templates name the sidecar's keys (pagecap measure names them): words/box `hl` (the line the narrator reads), `hl2`,
`quote` (a quote to select), box `headline` (newspaper line for the brush), `avatar` (a round picture / free margin spot),
`num` + parts (a number that counts up), `strike` / `circle` (a wording crossed out / the word written in), `title` (+ chars),
`bar` / `dur` + parts (a video player's progress bar + read-out), `origin` (where a photo card rises from), `blur…`
(private names / avatars). Cameras land on those boxes ({at, fit, fdx, fdy}) — no page px in the templates.
spec.pages comes from library/pages_prep.attach(spec) (expand.py does not read sidecars yet — CORE_REQUESTS).

    python3 library/_src/pages.py          → library/pages.json
"""
from common import write, opt

F = "pages"
LOOK = opt(values=["pg_white", "pg_teal", "pg_dark"], default="pg_white",
           doc="grade preset: pg_white for white pages, pg_teal / pg_dark for dark pages (YouTube dark, X dark)")
TILT = {"rx": 7.0, "ry": -9.0, "rz": -1.5}
DOF = {"px": 6, "band": 0.34, "ramp": 0.32, "far": 1, "near": 0.72}
PAGE = lambda doc, req=True: {"type": "document", "required": req, "pagecap": True, "max_px": 4600, "doc": doc}


def look(t="0", preset="{opt:look}", dur=0.05, vignette=0.95):
    return {"skill": "pg_look", "t": t, "params": {"preset": preset, "dur": dur, "vignette": vignette, "scan": {"period": 14, "amp": 0.026}}}


def ground(backdrop=False, op=None):
    p = {"dur": "=dur"}
    if backdrop:
        p.update({"backdrop": {"$if": "backdrop", "then": "{slot:backdrop}", "else": "{slot:page}"}, "backdrop_op": op or [["=t0", 0.34], ["=t0+dur*0.35", 0.2], ["=t0+dur*0.5", 0]], "blur": 26, "scale": 1.2})
    return {"skill": "pg_ground", "t": 0, "params": p}


def plane(cam, page="{slot:page}", nid="plane", t=0, dur="=dur", focus="hl", dof=None, **kw):
    p = {"surface": "{id:%s}" % nid, "page": page, "persp": 1700, "cam": cam, "dof": dof or DOF, "focus": focus, "drift": {"zoom": 0.008}, "shutter": 0.024}
    p.update(kw)
    n = {"skill": "screen_plane_3d", "id": nid, "t": t, "params": p}
    if dur is not None:
        n["dur"] = dur
    return n


def cam(t, dur, ease="inOutSine", nid="plane", **mv):
    return {"skill": "pg_camera", "t": t, "dur": dur, "params": dict({"surface": "{id:%s}" % nid, "ease": ease}, **mv)}


def arrive(at, fit=None, fit_h=None, fdx=0.0, fdy=0.0, nid="plane", d=0.6, ax=None, ay=None):
    """the page arrives already moving (a scroll that settles): the base key sits lower, this move lands it"""
    mv = {"at": at, "fdx": fdx, "fdy": fdy}
    if fit:
        mv["fit"] = fit
    if fit_h:
        mv["fit_h"] = fit_h
    if ax is not None:
        mv["ax"] = ax
    if ay is not None:
        mv["ay"] = ay
    return cam(0, d, "outCubic", nid, **mv)


def key0(at, fit=None, fit_h=None, fdx=0.0, fdy=0.18, tilt=True, **kw):
    k = {"at": at, "fdx": fdx, "fdy": fdy}
    if fit:
        k["fit"] = fit
    if fit_h:
        k["fit_h"] = fit_h
    if tilt:
        k.update(TILT)
    k.update(kw)
    return [["=t0", k]]


MARKER = {"red": {"color": "{brand:accent}", "edge": "rough"}, "yellow": {"color": "{brand:accent2}", "edge": "clean"}}


def marker(words, t, dur, page="{slot:page}", nid="plane", when=None):
    """the marker option: red rough | yellow clean (light pages multiply, dark pages keep their white text on top)"""
    n = {"skill": "highlighter_swipe", "t": t, "dur": dur,
         "params": {"surface": "{id:%s}" % nid, "page": page, "words": words, "times": [],
                    "color": {"$if": "=opt_marker=='yellow'", "then": "{brand:accent2}", "else": "{brand:accent}"},
                    "edge": {"$if": "=opt_marker=='yellow'", "then": "clean", "else": "rough"},
                    "mode": "auto", "lead": 0.1, "pad_y": 0.14}}
    if when:
        n["when"] = when
    return n


# a close-up on one line cuts its neighbouring words at the frame edges (ENGINE_FEEDBACK 10-16: a vision gate read 'natically' as
# a broken crop): the outer 13 % each side goes out of focus and a little darker, like a macro lens (lib2_edge_soft, the whole beat)
EDGE_SOFT = {"skill": "lib2_edge_soft", "t": 0, "dur": "=dur", "params": {"axis": "x", "width": 0.13, "blur": 14, "dark": 0.24, "ramp_in": 0, "ramp_out": 0}}

MARK_OPT = opt(values=["red", "yellow"], default="red", doc="red rough marker (r14 titles) | yellow clean highlighter (documents, white pages)")

T = []

# 1 ── a line of a real page, marked as the narrator reads it ──────────────────────────────────────────────────────
T.append({
    "id": "pages.marker_read", "family": F, "title": "Marker over a real line of a page (tilted page, word by word)",
    "use_when": "The narration quotes a line printed on a real page (article sentence, video title, infobox line): the tilted page settles on it and a marker runs over it word by word. Close-up: the line's other words run out of frame, defocused (intended).",
    "slots": {"page": PAGE("pagecap capture of the real page; words 'hl' = the line the narrator reads (≤ 2 lines)")},
    "options": {"marker": MARK_OPT, "look": LOOK},
    "dur": [2.0, 5.0], "dur_default": 3.2,
    "expand": {"skills": [
        look(), ground(),
        plane(key0("hl", fit=0.78, fdy=0.2)),
        arrive("hl", fit=0.78, fdy=0.0),
        cam("=dur*0.2", "=dur*0.78", "linear", dx=40, zmul=1.04),
        marker("hl", "=dur*0.18", "=dur*0.62"),
        EDGE_SOFT,
    ]},
    "example": {"page": "assets/pages/ww2_milestone.jpg"}, "example_options": {"marker": "yellow"},
    "preview_t": [0.4, 1.6, 2.9],
    "notes": "fit 0.62 = the line spans 62 % of the frame; the plane arrives moving (a settling scroll) so no frame is static. Light pages: the marker multiplies; dark pages: the page's white text is redrawn on top."})

# 2 ── open on a date, dive onto that day's headline ─────────────────────────────────────────────────────────────
# Engine v6 (Cuba, 0-2.2 s) showed two defects of the first version: the date was typed ON the page plane one screen above the
# headline — on a narrow capture that is the page's header (search bar, menu), so the date sat over printed text, on a small page
# card in the left third with an empty dark ground beside it; and the S-curve dive from there crossed the page's white margin
# (a near-white frame at ~2.2 s). Now: the page FILLS the frame from the first frame (zoom from the capture's own width), defocused
# and dimmed, the date types in screen space in its own clear band over it, then blurs away while the camera pushes onto the
# headline it was centred on all along (no travel over empty margins) and the focus racks in; the brush lands as it settles.
ZF = "(max(1920/{slot:page.pw}, 1080/{slot:page.ph})*1.1)"        # the zoom at which the capture covers the frame (+10 %)
COVER0 = {"x": "=clamp({slot:page.fx}, 960/%s+24, {slot:page.pw}-960/%s-24)" % (ZF, ZF),   # centred on the headline, clamped so
          "y": "=clamp({slot:page.fy}, 540/%s+24, {slot:page.ph}-540/%s-24)" % (ZF, ZF),   # the page's edges stay out of frame
          "zoom": "=" + ZF, "rx": 0, "ry": 0, "rz": 0}
T.append({
    "id": "pages.date_headline", "family": F, "title": "Typed date over the defocused page → push onto the day's headline → dry red brush",
    "use_when": "Opening of a story that starts on a date: the date types in big serif letters over the dimmed, defocused real page, then the camera pushes onto that day's front page / article headline as the focus racks in and a red dry brush wipes behind it.",
    "slots": {"date": {"type": "date", "required": True, "max_chars": 22, "doc": "the date as it reads: 'December 7, 1941'"},
              "page": dict(PAGE("pagecap capture (or a rectified photo + sidecar) of the front page / article; box 'headline' = the line the brush marks"), focus_box="headline"),
              "backdrop": {"type": "photo", "required": False, "doc": "a real photo of the event, far out of focus behind the page's edges"}},
    "options": {"look": LOOK},
    "dur": [4.0, 6.5], "dur_default": 5.0,
    "expand": {"skills": [
        look(preset="pg_teal", vignette=0.62), look("=dur*0.42", dur=0.6),
        ground(backdrop=True),
        plane([["=t0", COVER0]], focus="headline",
              dof={"px": [["=t0", 0], ["=t0+dur*0.6", 0], ["=t0+dur*0.7", 5]], "band": 0.36, "ramp": 0.32, "far": 1, "near": 0.75},
              blur=[["=t0", 13], ["=t0+dur*0.34", 13], ["=t0+dur*0.5", 0]], dim=[["=t0", 0.6], ["=t0+dur*0.34", 0.6], ["=t0+dur*0.6", 0]]),
        cam("0", "=dur*0.36", "linear", zmul=1.04),
        {"skill": "s_curve_travel", "t": "=dur*0.38", "dur": "=dur*0.2",
         "params": {"surface": "{id:plane}", "to": {"at": "headline", "zoom": "=min(1056/{slot:page.fbw}, 2.4*%s)" % ZF, "fdx": 0.02, "rx": 6, "ry": -8, "rz": -1.5},
                    "accel": 0.4, "pin": 4, "pout": 3}},
        {"skill": "brush_marker", "t": "=dur*0.585", "dur": 0.45, "params": {"surface": "{id:plane}", "page": "{slot:page}", "color": "{brand:accent}", "box": "headline", "pad_x": 0.06, "pad_y": 0.12}},
        cam("=dur*0.68", "=dur*0.3", "inOutSine", zmul=0.82, dy=60),
    ],
        "layers": [
            {"id": "date_text", "kind": "text", "text": "{slot:date}", "font": "{brand:display_font}", "weight": 700, "size": "=clamp(2300/max(8, len_date), 112, 170)",
             "color": "{brand:ink}", "space": "screen", "x": 960, "y": 500, "anchor": [0.5, 0.5], "align": "center", "order": 51,
             "glow": {"color": "{brand:ink}", "px": 16, "alpha": 0.4}, "shadow": {"color": "#000000", "blur": 18, "alpha": 0.8, "dy": 3},
             "reveal": {"mode": "typewriter", "t0": "=t0+0.12", "per": "=dur*0.27/max(6, len_date)", "cursor": False},
             "exit": {"mode": "blur", "t0": "=t0+dur*0.36", "dur": 0.3}, "in": "=t0", "out": "=t0+dur*0.44"}]},
    "sfx": [{"t": 0.12, "sound": "typewriter", "db": -14}, {"t": "=dur*0.585", "sound": "marker", "db": -12}],
    "example": {"date": "December 7, 1941", "page": "assets/pages/ww2_paper.jpg", "backdrop": "assets/pages/arizona_backdrop.jpg"},
    "preview_t": [0.5, 1.6, 2.6, 3.4, 4.6],
    "notes": "The WW2 opening (replicas/ww2_pages), fixed after engine v6: the date never sits on the page plane (no overlap with printed text); the page covers the frame from frame 1 (zoom from the capture's size, centre clamped so its edges stay out: slot focus_box), blurred 13 px and dimmed 60 % under the date (white pages too) (surface blur/dim keys: a flat plane has no DOF gradient); the push lands on the headline (zoom capped at 2.4x the cover zoom, the page still dimmed while it moves: no white smear frame); the brush lands as the camera settles."})

# 3 ── the person: a round portrait alone, the page reveals around it ────────────────────────────────────────────
T.append({
    "id": "pages.portrait_reveal", "family": F, "title": "Round portrait alone on the dark ground → the real page reveals around it → tilt",
    "use_when": "The narration introduces the person a page is about (a channel's owner, an article's subject): first only their round portrait with a soft glow, then the page fades up around it as the camera pulls back and tilts into 3D.",
    "slots": {"page": PAGE("pagecap capture; box 'avatar' = the page's own round picture (channel avatar, author photo) or a free margin spot beside the text"),
              "portrait": {"type": "photo", "required": True, "doc": "the person's face (square crop, real photo)"}},
    "options": {"keep": opt(values=["annotation", "own"], default="annotation", doc="annotation = the portrait stays on the page as a margin mark; own = it fades into the page's own avatar (same picture)"),
                "look": LOOK},
    "dur": [2.6, 4.6], "dur_default": 3.4,
    "expand": {"skills": [
        look(preset="pg_teal", vignette=0.62), look("=dur*0.24", dur=0.6),
        ground(),
        plane([["=t0", {"at": "avatar", "fit_h": 0.53, "fdy": 0.06, "rx": 0, "ry": 0, "rz": 0}]], focus="avatar",
              dof={"px": [["=t0", 0], ["=t0+dur*0.6", 0], ["=t0+dur*0.85", 6]], "band": 0.34, "ramp": 0.3, "far": 1, "near": 0.75}),
        arrive("avatar", fit_h=0.53, fdy=0.0, d=0.45),
        {"skill": "ui_isolate_reveal", "t": "=dur*0.18", "dur": "=dur*0.45",
         "params": {"surface": "{id:plane}", "page": "{slot:page}", "avatar": "{slot:portrait}", "box": "avatar", "keep": "=opt_keep=='annotation'",
                    "to": {"at": "avatar", "fit_h": 0.2, "fdx": -0.27, "fdy": 0.02}, "glow": {"color": "#F4EEDC", "px": 40, "alpha": 0.42}}},
        cam("=dur*0.6", "=dur*0.32", "inOutSine", dx=40, **TILT),
    ]},
    "example": {"page": "assets/pages/ww2_prologue.jpg", "portrait": "assets/pages/fdr_portrait.jpg"},
    "preview_t": [0.3, 1.3, 2.9],
    "notes": "r14's ui_isolate_reveal: the portrait is 53 % of the frame high when alone, 20 % once the page is there. Real photos only (never an AI face)."})

# 4 ── the r14 / WW2 opener in one beat ─────────────────────────────────────────────────────────────────────────────
T.append({
    "id": "pages.date_portrait_open", "family": F, "title": "Typed date → S-curve travel down to a round portrait → the page reveals around it",
    "use_when": "Intro of a video about a person / channel / institution: a date types in, the camera travels one screen down (S-curve, ~3x average speed at the peak) to the round portrait alone, then their real page reveals around it.",
    "slots": {"date": {"type": "date", "required": True, "max_chars": 24, "doc": "'15th of October, 2026' / 'December 7, 1941'"},
              "page": PAGE("pagecap capture; box 'avatar' = the round picture of the page or a free margin spot"),
              "portrait": {"type": "photo", "required": True, "doc": "the person's face (square, real photo)"},
              "backdrop": {"type": "photo", "required": False, "doc": "a real photo far out of focus behind the date"}},
    "options": {"keep": opt(values=["annotation", "own"], default="own", doc="own = the portrait is the page's avatar (YouTube); annotation = it stays as a margin mark"), "look": LOOK},
    "dur": [4.6, 7.5], "dur_default": 6.0,
    "expand": {"skills": [
        look(preset="pg_teal", vignette=0.62), look("=dur*0.72", dur=0.6),
        ground(backdrop=True, op=[["=t0", 0.32], ["=t0+dur*0.35", 0.2], ["=t0+dur*0.6", 0]]),
        plane([["=t0", {"at": "avatar", "ax": 0, "fit_h": 0.55, "fdx": -0.23, "fdy": 1.25, "rx": 0, "ry": 0, "rz": 0}]], focus="avatar",
              dof={"px": [["=t0", 0], ["=t0+dur*0.82", 0], ["=t0+dur*0.95", 6]], "band": 0.34, "ramp": 0.3, "far": 1, "near": 0.78}),
        {"skill": "type_date_follow", "t": 0.05, "dur": "=dur*0.3",
         "params": {"surface": "{id:plane}", "text": "{slot:date}", "at": "avatar", "screens": 1.25, "width": 0.86, "font": "{brand:display_font}", "weight": 700,
                    "cps": "=max(10, len_date/(dur*0.28))", "follow": {"from": 0.27, "to": 0.07, "tau": 0.5}, "click": "click_ui", "db": -30}},
        {"skill": "s_curve_travel", "t": "=dur*0.32", "dur": "=dur*0.42",
         "params": {"surface": "{id:plane}", "to": {"at": "avatar", "fit_h": 0.55}, "accel": 0.39, "pin": 4, "pout": 3}},
        {"skill": "ui_isolate_reveal", "t": "=dur*0.75", "dur": "=dur*0.24",
         "params": {"surface": "{id:plane}", "page": "{slot:page}", "avatar": "{slot:portrait}", "box": "avatar", "keep": "=opt_keep=='annotation'",
                    "to": {"at": "avatar", "fit_h": 0.24, "fdx": -0.25}, "glow": {"color": "#46E6F2", "px": 44, "alpha": 0.55}}},
    ]},
    "example": {"date": "15th of October, 2026", "page": "assets/pages/yt_channel.jpg", "portrait": "assets/pages/yt_avatar.jpg"},
    "example_options": {"look": "pg_teal"},
    "preview_t": [1.1, 2.8, 4.4, 5.7],
    "notes": "1:1 the r14 opening (EditorHumaid's Jake Doolittle edit): typing 11 cps, the camera follows the cursor (line start drifts from 27 % to 7 % of the frame), S-curve accel 0.39 / pin 4 / pout 3."})

# 5 ── a wording crossed out and replaced (drafts, edits, corrections) ──────────────────────────────────────────────
T.append({
    "id": "pages.strike_correction", "family": F, "title": "Draft line highlighted → red X over the struck wording → circle on the word written in",
    "use_when": "A document was edited by hand (a speech draft, a corrected report, a crossed-out name): the original line is highlighted as it is read, a red marker X strikes the words that were cut, the camera pushes onto the replacement and circles it.",
    "slots": {"page": PAGE("pagecap capture / measured scan; words 'hl' = the original line, box 'strike' = the words crossed out, box 'circle' = the replacement")},
    "options": {"look": LOOK},
    "dur": [3.4, 6.0], "dur_default": 4.6,
    "expand": {"skills": [
        look(), ground(),
        plane(key0("hl", fit=0.72, fdy=0.16, rx=8, ry=-10, rz=-1.8), focus=[["=t0", "hl"], ["=t0+dur*0.55", "strike"], ["=t0+dur*0.7", "circle"]]),
        arrive("hl", fit=0.72, fdy=0.04),
        cam("=dur*0.14", "=dur*0.5", "linear", dx=60, zmul=1.03),
        {"skill": "highlighter_swipe", "t": "=dur*0.1", "dur": "=dur*0.42",
         "params": {"surface": "{id:plane}", "page": "{slot:page}", "words": "hl", "times": [], "color": "{brand:accent2}", "edge": "clean", "mode": "multiply", "lead": 0.08, "pad_y": 0.12, "alpha": 0.9}},
        {"skill": "red_x_strike", "t": "=dur*0.58", "params": {"surface": "{id:plane}", "page": "{slot:page}", "box": "strike", "mode": "x", "frames": 7, "gap": 1.1, "color": "{brand:accent|darken:0.12}", "pad_y": 0.55}},
        cam("=dur*0.68", "=dur*0.14", "inOutSine", at="circle", zmul=1.22),
        {"skill": "marker_circle", "t": "=dur*0.76", "dur": 0.42, "params": {"surface": "{id:plane}", "page": "{slot:page}", "box": "circle", "color": "{brand:accent|darken:0.12}", "pad_x": 0.1, "pad_y": 0.22}},
    ]},
    "example": {"page": "assets/pages/ww2_draft.jpg"},
    "preview_t": [1.2, 2.9, 4.2],
    "notes": "The 'world history' → 'infamy' beat of ww2_pages. Marks are multiplied ink, so the pencil and the typewriter stay readable under them."})

# 6 ── a number on a page counts up in the page's own glyphs ───────────────────────────────────────────────────────
T.append({
    "id": "pages.number_count", "family": F, "title": "A number printed on a real page counts up (its own font) → its label is marked",
    "use_when": "The narration says a number that a real page prints (a death toll in an infobox, a price, a vote count): the camera settles on it, it counts up from 0 to the real value in the page's own glyphs, then the words after it are marked.",
    "slots": {"page": PAGE("pagecap capture with box 'num' (the number) + its parts (clean plate + glyph atlas: pagecap Browser.number_parts); optional words 'hl2' = the label to mark"),
              "number": {"type": "number", "required": True, "doc": "the value the page prints (2403) — it must be the same number"}},
    "options": {"mark": opt(values=["yes", "no"], default="yes", doc="mark the label ('hl2') after the count"), "marker": MARK_OPT, "look": LOOK},
    "dur": [2.0, 4.0], "dur_default": 2.8,
    "expand": {"skills": [
        look(), ground(),
        plane(key0("num", fit_h=0.055, fdx=-0.1, fdy=0.2), focus="num"),
        arrive("num", fit_h=0.055, fdx=-0.1, fdy=0.04),
        cam("=dur*0.22", "=dur*0.76", "linear", dx=20, zmul=1.035),
        {"skill": "number_race", "t": "=dur*0.14", "dur": "=dur*0.55",
         "params": {"surface": "{id:plane}", "page": "{slot:page}", "dur_box": "num", "total": "{slot:number.value}", "from": 0, "show_from": "=t0", "ease": "outCubic"}},
        marker("hl2", "=dur*0.72", "=dur*0.24", when="=opt_mark=='yes'"),
    ]},
    "example": {"page": "assets/pages/ww2_wiki.jpg", "number": 2403},
    "preview_t": [0.5, 1.2, 2.6],
    "notes": "The digits are the page's own glyphs (an atlas captured with the page's font) over a clean plate of the same pixels with the number made transparent — never retyped in another font."})

# 7 ── a real photo pops out of the page beside the line it illustrates ─────────────────────────────────────────────
T.append({
    "id": "pages.photo_card", "family": F, "title": "Line marked → a real photo card rises from it beside the text (optional red X)",
    "use_when": "A line of a page names a thing the viewer should see (a ship, a building, a product): the line is marked, then a white-bordered card with the real photo rises from it and settles beside the text. Optional red X when the thing is lost / denied.",
    "slots": {"page": PAGE("pagecap capture; words 'hl' = the line that names the thing"),
              "photo": {"type": "photo", "required": True, "doc": "a real photograph of the thing (public domain / licensed)"}},
    "options": {"x": opt(values=["none", "red"], default="none", doc="red = two rough marker strokes cross the card (lost / not this) — never over people"),
                "side": opt(values=["right", "left"], default="right"), "marker": MARK_OPT, "look": LOOK},
    "dur": [2.2, 4.2], "dur_default": 3.0,
    "expand": {"skills": [
        look(), ground(),
        plane(key0("hl", fit=0.42, fdx="=-0.16 if opt_side=='right' else 0.16", fdy=0.18)),
        arrive("hl", fit=0.42, fdx="=-0.16 if opt_side=='right' else 0.16", fdy=0.0),
        cam("=dur*0.2", "=dur*0.78", "linear", dx=24, zmul=1.03),
        marker("hl", "=dur*0.08", "=dur*0.32"),
        {"skill": "icon_card_pop", "id": "card", "t": "=dur*0.36", "dur": 0.9,
         "params": {"card": "{id:card}", "img": "{slot:photo}", "icon": None, "w": 0.3, "aspect": "{slot:photo.aspect}",
                    "from_page": {"surface": "{id:plane}", "at": "hl"}, "to": ["=0.74 if opt_side=='right' else 0.26", 0.4], "t1": "=t0+dur+0.05", "sound": "shutter", "db": -14}},
        {"skill": "red_x_strike", "t": "=dur*0.7", "when": "=opt_x=='red'", "params": {"card": "{id:card}", "frames": 9, "color": "{brand:accent|darken:0.15}", "px": 15}},
    ]},
    "example": {"page": "assets/pages/ww2_wiki.jpg", "photo": "assets/pages/arizona_burning.jpg"},
    "preview_t": [0.6, 1.4, 2.7],
    "notes": "r14's icon_card_pop with a REAL photo (Robin: real objects, not pictograms). The card rides with the page if the camera moves (follow)."})

# 8 ── a quote selected word by word (+ the closing dim) ──────────────────────────────────────────────────────────
T.append({
    "id": "pages.quote_select", "family": F, "title": "I-beam cursor → black text selection over a real quote, a beat behind the voice (optional closing dim)",
    "use_when": "The narrator reads a sentence printed on a real page that matters word for word (a declaration, a comment, a ruling): a cursor appears, a black selection runs over the words a beat behind the voice; as an intro's last beat the frame dims to black.",
    "slots": {"page": PAGE("pagecap capture; words 'quote' = the sentence (≤ 3 lines)")},
    "options": {"dim": opt(values=["no", "end"], default="no", doc="end = brightness 1 → 0.35 and the vignette closes, then black (an intro's last beat)"), "look": LOOK},
    "dur": [2.8, 6.0], "dur_default": 4.0,
    "expand": {"skills": [
        look(), ground(),
        plane(key0("quote", fit=0.72, fdy=0.18, rx=6.5, ry=-8.5, rz=-1.4), focus="quote"),
        arrive("quote", fit=0.72, fdy=0.0),
        cam("=dur*0.16", "=dur*0.84", "linear", dx=60, dy=14, zmul=1.06),
        {"skill": "selection_highlight", "t": "=dur*0.2", "dur": "=dur*0.55",
         "params": {"surface": "{id:plane}", "page": "{slot:page}", "words": "quote", "times": [], "lag": 0.27, "cursor_t0": "=t0+dur*0.1"}},
        {"skill": "pg_dim_end", "t": "=dur*0.78", "dur": "=dur*0.2", "when": "=opt_dim=='end'", "params": {"to": 0.35, "vignette_to": 1.6}},
    ]},
    "example": {"page": "assets/pages/ww2_milestone.jpg"}, "example_options": {"dim": "end"},
    "preview_t": [0.5, 2.0, 3.85],
    "notes": "Selection = r14's ending device (black fill, the page's own letters in white on top)."})

# 9 ── two pages, a whip cut between them ─────────────────────────────────────────────────────────────────────────
T.append({
    "id": "pages.whip_pair", "family": F, "title": "Page A marked → whip scroll + hard cut → page B arrives moving, marked",
    "use_when": "Two real pages answer each other (a claim and its source, a before and an after, the news and the record): the first line is marked, the camera whips down, a hard cut lands on the second page already moving and its line is marked.",
    "slots": {"page": PAGE("first capture; words 'hl'"), "page2": PAGE("second capture; words 'hl'")},
    "options": {"marker": MARK_OPT, "look": LOOK},
    "dur": [3.6, 6.4], "dur_default": 4.6,
    "expand": {"skills": [
        look(), ground(),
        plane(key0("hl", fit=0.6, fdy=0.16), dur="=dur*0.48"),
        arrive("hl", fit=0.6, fdy=0.0, d=0.5),
        marker("hl", "=dur*0.08", "=dur*0.3"),
        cam("=dur*0.42", "=dur*0.06", "inCubic", dy=230),
        plane(key0("hl", fit=0.6, fdy=0.2, rx=6.5, ry=-8, rz=-1.4), page="{slot:page2}", nid="plane2", t="=dur*0.48", dur="=dur*0.52"),
        arrive("hl", fit=0.6, fdy=0.0, nid="plane2", d=0.55) | {"t": "=dur*0.48"},
        cam("=dur*0.6", "=dur*0.4", "linear", nid="plane2", dx=40, zmul=1.04),
        marker("hl", "=dur*0.6", "=dur*0.32", page="{slot:page2}", nid="plane2"),
    ], "_whoosh": True},
    "sfx": [{"t": "=dur*0.46", "sound": "whoosh_deep", "db": -12}],
    "example": {"page": "assets/pages/ww2_prologue.jpg", "page2": "assets/pages/ww2_milestone.jpg"},
    "preview_t": [1.0, 2.1, 3.9],
    "notes": "The r14 cut (channel → watch page): the whip is an inCubic move of 230 px in 6 % of the beat; the second page arrives with an outCubic settle."})

# 10 ── an X post slides in over a dimmed page ─────────────────────────────────────────────────────────────────────
T.append({
    "id": "pages.post_over_page", "family": F, "title": "Page dims + blurs → a real X post slides in tilted, its text marked → it leaves",
    "use_when": "Someone's own post comments the page (the person reacting, an official account announcing): the page behind dims and blurs, the real post card slides in on its own tilted plane, its words are marked, then it slides away.",
    "slots": {"page": PAGE("the background capture; box 'hl' = where the page is looked at"),
              "post": PAGE("pagecap.tweet capture of the real post (transparent PNG); words 'hl' = the post text")},
    "options": {"marker": MARK_OPT, "look": opt(values=["pg_teal", "pg_dark", "pg_white"], default="pg_teal")},
    "dur": [3.0, 5.4], "dur_default": 4.0,
    "expand": {"skills": [
        look(), ground(),
        plane(key0("hl", fit=0.5, fdy=0.1), dim=[["=t0+dur*0.08", 0], ["=t0+dur*0.2", 0.5], ["=t0+dur*0.82", 0.5], ["=t0+dur*0.94", 0]],
              blur=[["=t0+dur*0.08", 0], ["=t0+dur*0.2", 7], ["=t0+dur*0.82", 7], ["=t0+dur*0.94", 0]]),
        arrive("hl", fit=0.5, fdy=0.0),
        cam("=dur*0.15", "=dur*0.85", "linear", dx=50, zmul=1.04),
        plane([["=t0", {"at": "hl", "fit": 0.56, "rx": 6, "ry": 12, "rz": 2.2, "sx": 2400, "sy": 60}]], page="{slot:post}", nid="post", focus="hl", order=1,
              dof={"px": 4, "band": 0.4, "ramp": 0.4, "far": 1, "near": 0.6}),
        {"skill": "s_curve_travel", "t": "=dur*0.1", "dur": "=dur*0.2", "params": {"surface": "{id:post}", "to": {"sx": 0, "sy": 0}, "accel": 0.3, "pin": 3, "pout": 3, "whoosh": "swoosh", "db": -12}},
        marker("hl", "=dur*0.32", "=dur*0.42", page="{slot:post}", nid="post"),
        cam("=dur*0.82", "=dur*0.12", "inCubic", nid="post", sx=-2600, sy=-140),
    ]},
    "example": {"page": "assets/pages/yt_channel.jpg", "post": "assets/pages/x_post.png"},
    "preview_t": [0.3, 1.9, 3.8],
    "notes": "r14 6.95-12.4 s. The post card is the official oEmbed render (pagecap.tweet), never a mock-up."})

# 11 ── the page's title types in while the camera pulls back ──────────────────────────────────────────────────────
T.append({
    "id": "pages.title_type", "family": F, "title": "The page's own title types in letter by letter while the camera pulls back to it",
    "use_when": "Arriving on a page whose title is the point (a video title, an article headline): the real title appears letter by letter (its own pixels, newest letter fading in) while the camera pulls back to show where it lives.",
    "slots": {"page": PAGE("pagecap capture; chars + box 'title' (one line)")},
    "options": {"page_bg": opt(values=["light", "dark"], default="light", doc="the page colour under the title (the typed title covers it first)"), "look": LOOK},
    "dur": [1.8, 3.6], "dur_default": 2.4,
    "expand": {"skills": [
        look(), ground(),
        plane(key0("title", fit=0.9, fdy=0.06), focus="title"),
        cam("=dur*0.25", "=dur*0.65", "inOutSine", at="title", fit=0.5, fdy=-0.16, rx=6.5, ry=-8, rz=-1.4),
        {"skill": "type_on_page_text", "t": 0.1, "dur": "=dur*0.42",
         "params": {"surface": "{id:plane}", "page": "{slot:page}", "chars": "title", "bg": {"$if": "=opt_page_bg=='dark'", "then": "#0F0F0F", "else": "#FFFFFF"}}},
    ]},
    "example": {"page": "assets/pages/yt_watch.jpg"},
    "preview_t": [0.35, 0.9, 2.2],
    "notes": "r14 18.1 s. The letters are cut from the capture itself — the font is the page's."})

# 12 ── comments / forum scroll with private names blurred ─────────────────────────────────────────────────────────
T.append({
    "id": "pages.censor_scroll", "family": F, "title": "Scroll down into comments (private names + avatars blurred) → one comment selected",
    "use_when": "The narration quotes what ordinary people wrote (comments, a forum, replies): the camera scrolls down the real page, every private name / avatar is blurred, and the quoted comment is selected word by word.",
    "slots": {"page": PAGE("pagecap capture; words 'quote' = the quoted comment; boxes 'blur0' … 'blurN' = private handles / avatars")},
    "options": {"look": LOOK},
    "dur": [3.0, 5.2], "dur_default": 3.8,
    "expand": {"skills": [
        look(), ground(),
        plane(key0("quote", fit=0.62, fdy=-0.55, rx=11, ry=-9, rz=-1.6), focus="quote"),
        {"skill": "s_curve_travel", "t": 0.05, "dur": "=dur*0.32", "params": {"surface": "{id:plane}", "to": {"at": "quote", "fit": 0.62, "fdy": 0.0}, "accel": 0.45, "pin": 3.5, "pout": 3}},
        cam("=dur*0.36", "=dur*0.64", "linear", dx=60, dy=10, zmul=1.05),
        {"skill": "censor_blur", "t": 0, "params": {"surface": "{id:plane}", "page": "{slot:page}", "box": "blur*", "px": 9, "radius": 0.25}},
        {"skill": "selection_highlight", "t": "=dur*0.4", "dur": "=dur*0.5", "params": {"surface": "{id:plane}", "page": "{slot:page}", "words": "quote", "times": [], "lag": 0.27, "cursor_t0": "=t0+dur*0.3"}},
    ]},
    "example": {"page": "assets/pages/yt_watch.jpg"},
    "preview_t": [0.4, 1.5, 3.4],
    "notes": "Robin's rule: blur private individuals' names / avatars. The example kit's viewers are blurred in the pixels too."})

# 13 ── a video page: progress bar + duration race to the full length ──────────────────────────────────────────────
T.append({
    "id": "pages.progress_race", "family": F, "title": "A video page's red progress bar + read-out race to the full length",
    "use_when": "The narration says how long a video / broadcast is ('almost an hour long'): on the real watch page the progress bar and its time read-out race to the end in the player's own font.",
    "slots": {"page": PAGE("pagecap.youtube_watch capture: boxes 'bar', 'dur', 'player' + parts (the read-out's glyph atlas; the read-out hidden before the screenshot)"),
              "length": {"type": "number", "required": True, "doc": "the video's length in seconds (57:59 → 3479)"}},
    "options": {"look": LOOK},
    "dur": [2.0, 3.8], "dur_default": 2.6,
    "expand": {"skills": [
        look(), ground(),
        plane(key0("dur", fit_h=0.05, fdx=-0.14, fdy=0.3, rx=6.5, ry=-8, rz=-1.4), focus="dur"),
        arrive("dur", fit_h=0.05, fdx=-0.14, fdy=0.12),
        cam("=dur*0.22", "=dur*0.78", "inOutSine", zmul=1.08, dx=-30),
        {"skill": "progress_race", "t": "=dur*0.14", "dur": "=dur*0.66",
         "params": {"surface": "{id:plane}", "page": "{slot:page}", "bar": "bar", "dur_box": "dur", "total": "{slot:length.value}", "from": 60, "color": "#FF0033", "knob_r": 13}},
    ]},
    "example": {"page": "assets/pages/yt_watch.jpg", "length": 3479},
    "preview_t": [0.4, 1.3, 2.4],
    "notes": "r14 22.3 s (counter_scrub). The read-out glyphs come from the player itself (pagecap youtube_watch writes the atlas)."})

# 15 ── from an article into the hi-res scan of the document it shows ──────────────────────────────────────────────
T.append({
    "id": "pages.scan_closeup", "family": F, "title": "Article → dive into the hi-res scan of the document it shows → line marked → red X → circle",
    "use_when": "An archive / museum / encyclopedia page shows a picture of a historical document: the camera dives from the article into the document (its hi-res scan registered over the picture) and the words the narrator reads are marked on the document itself.",
    "slots": {"page": PAGE("the article capture; box 'figure' = the picture of the document on the page"),
              "scan": PAGE("hi-res scan of the SAME document (same crop as the article's picture) + a sidecar measured on the scan: words 'hl'; boxes 'strike', 'circle' for the edit option")},
    "options": {"edit": opt(values=["strike", "none"], default="strike", doc="strike = a red X over 'strike', then a circle on 'circle' (a handwritten change)"), "look": LOOK},
    "dur": [3.6, 7.0], "dur_default": 5.2,
    "expand": {"skills": [
        look(), ground(),
        plane(key0("figure", fit=0.34, fdy=0.12), pages=[{"page": "{slot:page}"}, {"page": "{slot:scan}", "on": "{slot:page}", "at": "figure"}], kcap=3.0,
              focus=[["=t0", "figure"], ["=t0+dur*0.42", "hl", "{slot:scan}"], ["=t0+dur*0.7", "strike", "{slot:scan}"], ["=t0+dur*0.8", "circle", "{slot:scan}"]]),
        arrive("figure", fit=0.34, fdy=0.0),
        {"skill": "s_curve_travel", "t": "=dur*0.2", "dur": "=dur*0.2",
         "params": {"surface": "{id:plane}", "to": {"at": "hl", "page": "{slot:scan}", "fit": 0.78, "fdy": 0.06, "rx": 8, "ry": -10, "rz": -1.8}, "accel": 0.42, "pin": 3.5, "pout": 3}},
        cam("=dur*0.4", "=dur*0.34", "linear", dx=36, zmul=1.03),
        {"skill": "highlighter_swipe", "t": "=dur*0.42", "dur": "=dur*0.26",
         "params": {"surface": "{id:plane}", "page": "{slot:scan}", "words": "hl", "times": [], "color": "{brand:accent2}", "edge": "clean", "mode": "multiply", "lead": 0.08, "pad_y": 0.12, "alpha": 0.9}},
        {"skill": "red_x_strike", "t": "=dur*0.71", "when": "=opt_edit=='strike'",
         "params": {"surface": "{id:plane}", "page": "{slot:scan}", "box": "strike", "mode": "x", "frames": 7, "gap": 1.1, "color": "{brand:accent|darken:0.12}", "pad_y": 0.55}},
        dict(cam("=dur*0.78", "=dur*0.1", "inOutSine", at="circle", page="{slot:scan}", zmul=1.2), when="=opt_edit=='strike'"),
        {"skill": "marker_circle", "t": "=dur*0.84", "dur": 0.42, "when": "=opt_edit=='strike'",
         "params": {"surface": "{id:plane}", "page": "{slot:scan}", "box": "circle", "color": "{brand:accent|darken:0.12}", "pad_x": 0.1, "pad_y": 0.22}},
    ]},
    "example": {"page": "assets/pages/ww2_prologue.jpg", "scan": "assets/pages/ww2_draft.jpg"},
    "preview_t": [0.5, 2.9, 3.9, 4.9],
    "notes": "ww2_pages 8.6-14.5 s: the article's picture of Draft No. 1 (876 px) gets the NARA scan (2400 px) drawn over it at the same place (kcap 3 = up to 3 window px per page px), so the camera can go from the whole page to one handwritten word."})

# 14 ── a newspaper front page: land on the headline, brush, pull back ─────────────────────────────────────────────
T.append({
    "id": "pages.headline_brush", "family": F, "title": "Front page: the camera lands on the headline, a red dry brush wipes behind it, pull back over the page",
    "use_when": "A newspaper / magazine front page of the day (Robin's favourite: newspapers in the intro): land on the headline, a red dry brush wipes behind it as it is read, then the camera glides back over the rest of the page.",
    "slots": {"page": PAGE("capture or rectified photo of the front page + sidecar; box 'headline' (the line to brush), optional 'headline2' (the next line the camera glides to)")},
    "options": {"look": LOOK},
    "dur": [2.2, 4.4], "dur_default": 3.0,
    "expand": {"skills": [
        look(), ground(),
        plane(key0("headline", fit=0.62, fdy=0.22, rx=6, ry=-8, rz=-1.5), focus=[["=t0", "headline"], ["=t0+dur*0.6", "headline2"]]),
        arrive("headline", fit=0.62, fdy=0.0, d=0.55),
        {"skill": "brush_marker", "t": "=dur*0.18", "dur": "=min(0.6, dur*0.18)", "params": {"surface": "{id:plane}", "page": "{slot:page}", "color": "{brand:accent}", "box": "headline", "pad_x": 0.06, "pad_y": 0.12}},
        cam("=dur*0.45", "=dur*0.5", "inOutSine", at="headline2", fit=0.8, fdy=-0.08),
    ]},
    "example": {"page": "assets/pages/ww2_paper.jpg"},
    "preview_t": [0.3, 0.9, 2.7],
    "notes": "ww2_pages 3.1-5.8 s. A photographed paper is rectified to its corners first (no perspective left in the 'page')."})

if __name__ == "__main__":
    for t in T:
        t.get("expand", {}).pop("_whoosh", None)
        t["packs"] = ["pages"]
    write(F, T)
