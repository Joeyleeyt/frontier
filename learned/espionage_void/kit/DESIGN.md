# gen_mole "VOID" — design notes for "The FBI Agent Who Spied for Moscow for 22 Years"

**Learned from:** "How the FBI Caught America's Greatest Traitor" (YouTube 4eLVEJbaFHY, 1.66M views, about 20x its
channel's usual views, April 2025). It tells the same story, so it is the niche's proof of what works. The full analysis
is in `~/.frontier-learn/autostyle2/build/v21/fbi/STYLE.md`, and the reference frames are in `.../fbi/ref/`.

We copied the technique only: no channel name, logo, sting, disclaimer card or borrowed film clips.
The previous LATENT kit was invented without a reference and is kept in `_prev_latent/`.

## What the reference does (and the old Frontier look did not)
1. **The void collage.** 82 s without a cut: one camera trucking through black. Cut-outs (the smiling portrait, police
   star, agency seal, GRU emblem, hammer and sickle) and white line icons rise into it with a white glow. Key words
   in lowercase heavy grotesk assemble letter by letter (tracking-in). Money and names are lemon.
   -> kit types `year`, `portrait`, `emblem`, `money`, `fallen`, `hedcut`, `icons`. Each one enters on a pan from the
   right and leaves on a pan to the left, so 2-4 placed back to back play as one continuous move.
2. **Words as they are spoken over dark footage.** The words are small (44-52 px), lowercase and placed in the quiet
   part of the frame. The second line is italic, and the key word sits in a lemon box or a full-width black bar.
   -> `onfootage`, `bar`, and the caption mode `pop` (Inter Bold 48, lemon key word) for the rest.
3. **Pure-black beats.** One word at a time ("so / he / did / it"), then a big glowing bold-oblique payoff, then a
   2-frame grey flash. -> `beat` (swap / build / sub+payoff; the words go in `say`, since `words` is the director's anchor).
4. **Props and texture passages:** the red 1970s TV with archive photos (`tv`), the typewriter macro (`typewriter`)
   and VHS breakup for doubt (`glitch`).
5. **The 3D grey-mannequin reconstruction** of the drop at the footbridge (65 s cold open). -> `threed.preset
   documentary` (white faceless mannequins) stays. Running the 3D intro is the 3D session's job.

## This film, beat by beat (a plan the director can follow)
| script | scene |
|---|---|
| "February eighteenth, two thousand one. Foxstone Park…" | `year` 2001 / "february 18" / "foxstone park, virginia" + icon bridge; footage or the 3D reconstruction under the rest of the line |
| "His name is Robert Hanssen. Twenty-five years with the FBI" | `portrait` (his real photo cut out, badge + seal fly in, lemon name) -> `bar` "twenty-five years / with the fbi / hunting spies" |
| "The man trusted to hunt the mole was the mole." | `beat` the / man / hunting / the / mole -> **was the mole** |
| "By 1979, short on money, he approached Soviet military intelligence" | `year` 1979 -> `emblem` hammer_sickle "Soviet / military / intelligence" (back to back = one move) |
| "His wife caught him… confessed to a priest, he stopped." | `glitch` "he confessed to a priest" / "he stopped" |
| "In 1985… he reached out again" | `beat` he / reached / out -> **again** (grey flash into the next shot) |
| "now working for the KGB, signing his letters 'Ramon Garcia.'" | `emblem` shield "now / the KGB / Ramon Garcia" -> `typewriter` RAMON GARCIA |
| "At home: daily Mass, six children, Opus Dei." | `bar` over the church/suburb footage: "at home / daily mass / six children / opus dei" |
| "twenty-two years of dead drops… a chalk mark meaning 'package ready.'" | `icons` no_meet, bridge, chalk + lemon "package / ready" |
| "around one point four million dollars, cash and diamonds" | `money` $1.4 / million / cash and diamonds |
| "At least one agent was executed." | `fallen` 3 silhouettes -> US flag, "Executed" |
| "surveilling an innocent officer named Brian Kelley" | `hedcut` Brian Kelley / "cia officer, innocent" (his photo only if verified; else the name alone + eye icon) |
| "seven million dollars for a smuggled Moscow file… one fingerprint" | `money` $7 / million / "for one file" + icons file, print |
| "He was arrested at that same footbridge…" | footage + `tv` with the 2001 booking photo |
| "life without parole… ADX Florence" | `onfootage` "life without / **parole**" over the prison aerial |
| "Twenty-two years. One footbridge. Case closed." | `beat` build "twenty-two years one footbridge" -> `beat` sub "case" + **closed** (lemon) |

## Rules kept from Robin's taste
- Smoothstep on every move of the frame. Pans are 640 px in 0.8 s (peak 1,200 px/s) and SHUTTER blurs them. Nothing bounces.
- Real pictures first. A person's photo arrives only through photofx (`photo_types`). Without one, the scene sets the name in type, never initials on a plate.
- Type shows the sentence's own key words, 1-6 at a time, as the reference does. It is never a summary, and no English words are hard-coded in the kit.
- Footage is full frame with no inset frame, graded `cold_steel`, and the strict_text rule stays on.

## look_overrides.json (measured, see STYLE.md)
frame full · grade cold_steel · push slow_in · flash_white on reveals, glitch_slice on time jumps · one punch_detail
on reveals · captions pop (Inter 48, lowercase, lemon key) · textfx focus_pull, centre_small, soft glow · maps dark_globe
· photofx fade/push/rise, no label · headlines newsprint_dark with a lemon marker · sound tense_investigation +
cinematic_subtle · threed documentary · cinema dark, no year cards (the kit's `year` does it).
`pacing` (cut 2.7 s, hook 65 s, scene share 0.45 hook / 0.18 body, a graphic window every 0.5 min = make_video's step, min 30 s) is written, but
autostyle._gk_overrides drops it today: it is a style key, not a look key (open issue).
