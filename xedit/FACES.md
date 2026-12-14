# XFACES: living photos, face masks and the photo-card fan (XCOMP pack `faces`)

Learned on 2026-10-15 from two thevfxcobra references, which Robin called "insane":
- **r12** (2105762367703269806). The people in the photo come alive: their heads move, smiles open, they blink. Then a sad-clown mask paints on top to bottom on every face and keeps moving with the faces.
- **r15** (2098548931005129044). Three photo cards fly out from behind the subject.

The study notes, replicas and logs live in `~/frontier_refs/xfaces` (PLAN.md, study/, replicas/theranos).

## The pieces
| file | runs in | what |
|---|---|---|
| `faces.py` | Frontier's python3 | Turns a photo into a living clip: cut-out → plate on chroma green → AI image-to-video (`shorts_shots._i2v_call`, default `kie_kling3_pro`, $0.09/s) → `faces_worker.py bake`. All of it is cached in the output folder. |
| `faces_worker.py` | MediaPipe venv (`XFACES_PY`, default `~/frontier_refs/xfaces/.venv/bin/python`) | Chroma key held to the still cut-out's silhouette, despill, `erase` rules, grade, rim light. Then 478-point face landmarks per frame (smoothed, identity-tracked), mask presets painted per frame (`clown`), a top→bottom reveal wipe per face, a glint, and a WebM VP9 with alpha. |
| `js/skills_faces.js` | XCOMP page | `living_subject`, `backlight_glow`, `card_fan_reveal`, `whip_pan`, `camera_frame`, plus a core patch so `video` layers draw (CORE_REQUESTS.md) and two fixes for the cobra2 coin. |

## Making a living clip (Python)
```python
from xedit import faces
clip = faces.living_clip(photo, out_dir, seconds=8, who="the woman",
                         face_h=0.21, face_c=(0.5, 0.30),            # where the face sits on the 1920×1080 plate
                         paint={"preset": "clown", "t0": 5.9, "dur": 0.18, "stagger": 0.035},   # s from the clip start
                         glint={"t0": 7.35}, grade={"sat": 1.1, "contrast": 1.08, "warm": 0.025},
                         rim={"color": [255, 46, 90], "px": 16, "alpha": 0.42},
                         erase=[{"rect": [1212, 540, 1340, 1080], "rule": "all"}])   # leftovers of the photo (chair)
# → clip["webm"], clip["info"]["crop"] (plate px), clip["usd"]
spec["videos"]["live"] = faces.video_uri(clip["webm"])
spec["timeline"].append({"skill": "living_subject", "t": 14.6, "video": "live", "crop": clip["info"]["crop"]})
```
CLI: `python3 -m xedit.faces living PHOTO OUT_DIR --seconds 8 --paint 5.9 --glint 7.35`.
To re-time the mask without paying again: `python3 -m xedit.faces rebake OUT_DIR --paint T --glint T`. It reads `OUT_DIR/erase.json` and `look.json` if they exist.

## Mask presets
- `clown`: the r12 sad-clown make-up. It is painted per frame from the 478 landmarks (white base on skin only, by hue; blue eye diamonds; red brows, nose and sad mouth), keeps the face's shading and texture, and is revealed by a hard top→bottom wipe per face (`dur` 0.18 s, faces `stagger` 0.035 s, highest face first).
- `prop`: a face-anchored prop (r15's crown). `{"preset": "prop", "src": "crown.png", "t0": 1.0, "drop_dur": 0.55, "lift": 0.22, "width": 1.35, "drop": 0.9}` drops it onto the head with a bounce, then it follows the head (roll from the eye line). The crop grows so the prop fits. A ready crown is at `~/frontier_refs/xfaces/assets/crown.png` (AI prop, kie, $0.03).

## From the director (no hand work)
The director writes a `living_subject` node with a `photo` instead of a prepared video:
```json
{"skill": "living_subject", "id": "holmes", "t": 14.6, "until": 23.0, "photo": "holmes_tc.jpg", "who": "the woman",
 "mask": {"preset": "clown", "t": 20.5, "person": "Elizabeth Holmes", "kind": "founder",
          "verdict": "Convicted 3 Jan 2022 of defrauding investors"},
 "glint_t": 21.95, "face_h": 0.21, "face_c": [0.5, 0.30]}
```
Then `faces.prepare_spec(spec, work_dir)`, or `faces.render(spec, out)` which does the prep and then `xcomp.render`, takes care of the rest:
- makes the clip, paid once and cached;
- checks `mask_allowed()`: a named public figure plus a documented verdict, otherwise there is no mask;
- bakes it, embeds it in `spec["videos"]` and fills in `video`/`crop`/`plate`.

## Measured (Holmes, 2026-10-15)
- Kling 3.0 pro, 8 s, 1080p: **$0.72**, about 8 min on kie. The motion matches r12 closely (laugh → smile → neutral, blinks, small head turns), and the green stayed flat.
- Bake: 241 frames at 30 fps (8 s), 21 s on the CPU. The WebM is 2.6 MB.
- XCOMP: 50–110 ms per frame with the video layer.

## Rules (quality and ethics)
- Use a real photo of the person, never an AI face. The I2V model only adds motion and has to keep the plate flat green (the prompt says so).
- Masks are verdicts, so use them only when the narration states an established wrongdoing or a public failure (Holmes was convicted on 3 Jan 2022). Never on victims, private people or minors.
- Keep the face at least 120 px tall on the plate (face_h ≥ 0.12). Smaller faces track badly.
- In `card_fan_reveal`, portraits are cut-outs of real photos. The card colours follow the brand kit when there is one (the r15 default is blue / pink / yellow).
