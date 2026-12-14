"""HEADS templates, part 2 (library/heads2.json, family heads) — the vanishing commissar on its own: the first act of
heads.verdict_triptych (createwadnan r03, skills_intel_a evidence_collage_board + skills_heads photo_vanish) as a 3-4 s beat,
and a one-print version. The retouched print must be REAL (Yezhov retouched out of the 1937 canal photo) or a removal made
only for a documented erasure — the template never invents one. Replica: frontier_refs/xedit/replicas/r03_heads.
heads.json (the triptych) is written by its own session; this file only adds templates.
    python3 xedit/library/_src/heads2.py
"""
import copy
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib2common import *                                            # noqa: F401,F403

A = "assets/heads"
LOOKS = ["paper-collage", "dark-archival"]
TRIP = {t["id"]: t for t in json.loads((LIB / "heads.json").read_text(encoding="utf-8"))}["heads.verdict_triptych"]
NODES = {n["id"]: n for n in TRIP["expand"]["skills"]}
SPEC = copy.deepcopy(TRIP["spec"])
SLOTS = TRIP["slots"]


def finish():
    n = copy.deepcopy(NODES["finish"])
    return n


def board(photos, layout, links, note_at=None, strip_at=None):
    """the triptych's board node; note / strip always exist (the skill draws the paper pieces), an empty slot leaves them blank"""
    n = copy.deepcopy(NODES["board"])
    p = n["params"]
    p["end"] = END
    p["photos"] = photos
    p["layout"] = layout
    p["links"] = links
    if note_at:
        p["note"].update(note_at)
    if strip_at:
        p["strip"].update(strip_at)
    return n


def vanish(target, src_slot, t_frac=0.6087, d_frac=0.2174, c_frac=0.4348):
    n = copy.deepcopy(NODES["vanish"])
    n["when"] = None
    n.pop("when")
    n["t"] = f"=dur*{t_frac}"
    p = n["params"]
    p.update({"target": target, "src": "{slot:%s}" % src_slot, "dur": f"=dur*{d_frac}", "end": END, "circle_t": f"=t0+dur*{c_frac}"})
    return n


def camera(to=1.38, whip=True, x=0, y=0):
    n = copy.deepcopy(NODES["camA"])
    n["dur"] = "=dur-0.002"
    n["params"].update({"x": x, "y": y})
    n["params"]["zoom_ramp"]["to"] = to
    n["params"]["whip"] = whip
    return n


FACE_OPTS = {"face_u": num_opt(0.705, 0.05, 0.95, "the erased face in the print (0 = left)"),
             "face_v": num_opt(0.665, 0.05, 0.95, "the erased face in the print (0 = top)")}
T = []

# 1 ── the board with the vanish (act 1 of the triptych, alone) ─────────────────────────────────────────────────────────
T.append({
    "id": "heads.board_vanish", "family": "heads",
    "title": "Evidence board: three prints, a note and the place → a red loop circles one face → he dissolves out of the print",
    "use_when": "A person the regime erased (Yezhov retouched out of the canal photo, Trotsky, a purged official): the context board builds, a red marker loop circles his face on one print, then he dissolves out of it and the loop stays around nothing.",
    "slots": {k: copy.deepcopy(SLOTS[k]) for k in ("board_a", "board_b", "board_c", "board_b_gone", "place_word", "note_lines", "board_text_a", "board_text_b", "slate")},
    "options": FACE_OPTS,
    "dur": [3.0, 4.6], "dur_default": 3.6,
    "expand": {"skills": [finish(), board(["{slot:board_a}", "{slot:board_b}", "{slot:board_c}"], copy.deepcopy(NODES["board"]["params"]["layout"]), [[0, 2], [1, 2]]),
                          vanish("{id:board}_ph1", "board_b_gone"), camera(), end_node()]},
    "spec": SPEC, "fonts": ["Babylonica"],
    "sfx": [{"t": "=dur*0.4348", "sound": "marker", "db": -14}],
    "example": {k: TRIP["example"][k] for k in ("board_a", "board_b", "board_c", "board_b_gone", "place_word", "note_lines", "board_text_a", "board_text_b")},
    "example_options": {"face_u": 0.705, "face_v": 0.665},
    "preview_t": [0.5, 1.4, 2.4, 3.4],
    "notes": "replicas/r03_heads 0-3.07 s (heads.verdict_triptych's first act) as a beat: the board's pieces on the pose clock, the loop at 43 % of the beat, the dissolve 61-83 %, the speed-ramp camera pushes to 1.38 and accelerates out."})
T[-1]["slots"]["board_b_gone"]["required"] = True
T[-1]["slots"]["board_b_gone"]["doc"] = ("board_b with the person retouched out, SAME framing: the real retouched print aligned onto the original, or a "
                                         "removal made only for a documented erasure")

# 2 ── one print, one loop, one vanish ──────────────────────────────────────────────────────────────────────────────────
ONE = [{"u": 0.6, "v": 0.5, "w": 0.48, "h": 0.66, "rot": 3, "focus": [0.5, 0.5]}]
T.append({
    "id": "heads.print_vanish", "family": "heads",
    "title": "The vanishing commissar: one big print on the board, a red loop circles a face, he dissolves out of the photo",
    "use_when": "The moment a person is erased from history, on one photograph (Yezhov and the canal photo): the print lies big on the dark board, the camera creeps in, a red loop circles his face, he dissolves out and the loop stays around the empty spot.",
    "slots": {"photo": dict(copy.deepcopy(SLOTS["board_b"]), doc="the original print (a real photograph)"),
              "photo_gone": dict(copy.deepcopy(SLOTS["board_b_gone"]), required=True,
                                 doc="the same print with the person retouched out, SAME framing (the real retouched print, or a removal made only for a documented erasure)"),
              "place_word": dict(copy.deepcopy(SLOTS["place_word"]), required=False, doc="optional: the place in lowercase on the torn strip ('moscow')"),
              "note_lines": dict(copy.deepcopy(SLOTS["note_lines"]), required=False, doc="optional: 2-4 short red handwritten lines on the sticky note"),
              "slate": copy.deepcopy(SLOTS["slate"])},
    "options": FACE_OPTS,
    "dur": [2.8, 4.4], "dur_default": 3.4,
    "expand": {"skills": [finish(), board(["{slot:photo}"], ONE, [], note_at={"u": 0.29, "v": 0.32, "rot": -3}, strip_at={"u": 0.66, "v": 0.76, "rot": -5}),
                          vanish("{id:board}_ph0", "photo_gone", 0.58, 0.22, 0.36), camera(to=1.18, x=60, y=0), end_node()]},
    "spec": SPEC, "fonts": ["Babylonica"],
    "sfx": [{"t": "=dur*0.36", "sound": "marker", "db": -14}],
    "example": {"photo": f"{A}/board_canal.jpg", "photo_gone": f"{A}/board_canal_gone.jpg", "place_word": "moscow",
                "note_lines": ["Yezhov, NKVD", "shot 1940,", "then erased"]},
    "example_options": {"face_u": 0.705, "face_v": 0.665},
    "preview_t": [0.4, 1.3, 2.2, 3.2],
    "notes": "photo_vanish on a single print: the retouched copy (same framing) fades in over the original in stepped poses, so only the erased figure changes; the marker loop is drawn 0.33 s on the face first and stays. Study r03: the erasure is shown, never narrated over a static frame."})

for t in T:
    t.setdefault("packs", ["intel_a", "heads"])
write_family("heads2", T, LOOKS)
