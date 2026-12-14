# Frontier engine v6 — contract for the upgrade builders (2026-10-14)

Source of truth: the bibles in ~/frontier_refs/bibles/ (EDIT_GRAMMAR, INTROS, STORYTELLING, SOUND, VISUAL_SYSTEMS,
AUTOSTYLE_V3, STYLE_2D, FAST_STYLE) written from 25 reference videos (~/frontier_refs/jobs, notes/). Every rule there cites
reference timestamps; when a bible and the pixels disagree, the pixels win (python -m stylecopy.tools on the job folders).

## Safety rules (Robin renders real videos on this machine every day)
- Everything new is OPT-IN per style: `look.v6 = true` (or a sub-key like `look.v6.sound`) switches a module on. Styles without
  it render exactly as today. The new default look for a bare title (Documentary / ✨ AI Style) turns v6 on at the very end,
  after the regression check passes.
- New code goes in NEW modules. Shared hot files (make_video.py, director.py, cinema.py, sfx.py, maps.py, kits.py, styles.py,
  textfx.py, autostyle.py, studio/*) are edited only by the INTEGRATOR, with `<file>.bak-v6-1014` backups, tiny additive hooks,
  re-read right before each Edit (other sessions edit them too). Builders write their hook proposal as a patch description in
  ~/frontier_refs/v6/HOOKS/<module>.md instead of editing shared files.
- No change to a running job's files; tests use their own job folders under ~/frontier_refs/v6/<builder>/.
- Heavy work through /usr/bin/python3 ~/pharos3d/gpurun.py <label> nice -n 10 <cmd>; keep the disk above 15 GB free.

## Modules (one owner each)
| module (new) | bible | what it does | consumed by |
|---|---|---|---|
| `onset.py` + `editplan.py` | EDIT_GRAMMAR | acoustic onset retiming of whisper words; the cut plan: sentence/clause-start cuts with a per-style lead (TIGHT ±2 f / STANDARD −3 f / ANTICIPATING −6..−12 f), noun cuts only for lists/entities/punch words, hold rule (a change every ≤ 3.5 s), intro shape A-F, transitions by structural role (4 families), join kinds (12), stepped-motion spans, number/label timing | make_video timeline builder, director |
| `soundplan.py` | SOUND | sound_plan.json from beat tags + word times + picture plan: cue sheet (new cue every 23-75 s, swap at pauses/hits), bass in/out (high-pass bed versions), typed silences + pre-hit holes, SFX only on turns/events (never on plain cuts), NO ducking (gap lifts instead), 3 registers ESSAY/TRAILER/SCORE | sfx.mix, epidemic_sound, cinema pauses |
| `storyshape.py` + prompts v4 + `lint4.py` | STORYTELLING | 10 story shapes with beat templates chosen per title, hook engines, doors (questions answered at once / timed loops ≤ 1 per 2 min), payoff ledger, long-long-short craft, beat tags (HOOK_END, DOOR, VERDICT, TURN, REVEAL, FACT_HOLE, QUOTE, CALLBACK…) emitted beside the narration, lint v4 calibrated to pass ≥ 11/15 refs | outline/script prompts, scriptdoctor, editplan, soundplan |
| `intros/` | INTROS | 8 intro presets (VERDICT, MENU, IRONY, EVIDENCE, THESIS, …) as beat sheets realised with our own motion graphics + footage + 12-fps posterize spans; zero-AI-signature rules; picks a preset per title; 30-60 s | make_video (cold open), director |
| `visual6/` (maps v2, containers, textures, 3D bridges) | VISUAL_SYSTEMS | 9 map families chosen per sentence type with the hop-camera law and in-plane labels (reuse TERRA/MERIDIAN engines where they fit); archive law (never regrade real footage; era containers: film gate, 4:3 gate, print, CRT room); texture by source; 2-3 type families per style; 3D job split + 3D-to-footage bridges + faster 3D (hook + one set piece per chapter, 25 fps for action) with GPU-free 2.5D fallbacks | director, maps, threed |
| `autostyle3.py` + `lookreg/grammar.py` + `novelty.py` | AUTOSTYLE_V3 | 18-organ genome per title, coupling rules, novelty tests (T0-T2) vs every shipped style/reference, director device menu | ✨ AI Style |
| `lumen.py` + `assets/lumen/` + styles/lumen.json | STYLE_2D | the new 2D style LUMEN (visuals plugin, Canvas2D device templates, hero set pieces) | make_video look.visuals |
| UI + voice | INTROS/§UI notes | Studio: clear "make your own style" path (Style Copier + Claude Code), render-time estimate on every style card and in the composer (measured from real job logs; 3D shown separately), 3D = an option, never a default; OpenRouter ElevenLabs v4 voice provider (POST /api/v1/audio/speech, model elevenlabs/eleven-v4, voice names; key OPENROUTER_API_KEY or ~/.frontier/keys/openrouter.key; words via whisper) with "callum" selectable | studio/, voices, make_video TTS |

## Shared contracts
- Word clock: `onset.retime(words, audio) -> words` (same dicts, `s` moved to the acoustic onset, `s_whisper` kept).
- Beat tags: `job/beats.json` = [{i, tag, sentence, t0, t1, payload}] written next to the script by storyshape; everyone reads it.
- Edit plan: `job/edit_plan.json` = {shape, lead_f, shots:[{t0, t1, kind, sentence, noun, source_hint, join, transition, stepped}],
  holds, intro:{preset, t0, t1}}.
- Sound plan: `job/sound_plan.json` = {register, cues:[{t0, t1, role, mood, bass}], silences:[{t, dur, type}], sfx:[{t, name, db}]}.
- Each module has a CLI that runs on a finished old job folder (voice + words + script present) and writes its JSON, so the
  integrator can test without re-voicing.
