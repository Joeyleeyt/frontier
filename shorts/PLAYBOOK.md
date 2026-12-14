# Frontier short-form playbook

How Frontier writes 9:16 sales videos (15-75 s) with an AI presenter, for any product. The machine-readable twin is `shorts/library.json`: the script writer (`shorts_brief.py`) reads the same formats, hooks, shot grammar, personas, CTAs and guard-rails listed here, so the two never disagree. The claims linter's keyword lists live in `shorts/claims_rules.json`.

Placeholders: `{problem}` `{object}` `{audience}` `{fix1}` `{fix2}` `{fix3}` `{product}` `{product_name}` `{brand}` `{category}` `{result}` `{timeframe}` `{task}` `{cause}` `{goal}` `{deadline}` `{price}` `{keyword}` `{deliverable}` `{benefit}` `{number}` `{quirk}`. Templates are English; the writer localises them idiomatically, never word for word.

## 1. What makes a short sell

1. **Frame 0 is already the proof.** No intro, no logo: the first word lands in the first 0.1 s, mid-action, with the proof object in hand and the hook text on screen. The picture completes the sentence ("**This** is…").
2. **A pattern viewers can check on themselves:** rule of three, a list of the usual fixes, two states in one frame.
3. **Myth-bust opens a loop:** "Not X. Not Y. And definitely not Z." People who tried those feel understood and want the answer.
4. **Value first, demonstrated.** A safe, true, doable tip with exact amounts, done on camera with the hands. It buys reciprocity and saves.
5. **Concession, then upgrade:** "This helps. But if you want it easier…" The product accelerates something the viewer already accepted, and the turn is acted out (the product comes up into frame on the bridge word).
6. **The product sentence reuses the vocabulary the tip just taught,** so it feels proven.
7. **One persona, one world.** Same face, hair, wardrobe and room in every shot. Authority is *shown* (skill, set, doing every step), never *asserted* (titles, years, clients).
8. **Cut at every sentence pause** (average shot 2.4-3.2 s). Same-keyframe jump cuts read as natural creator edits; scale changes every few shots keep it alive.
9. **Gestures land on keywords:** product up on its name, tray out on "But", glass up on "morning".
10. **Premium captions:** tight sans with one italic-serif keyword, or heavy caps with one coloured word, centred on the chest.
11. **Calm, compressed voice** (one ElevenLabs v4 take, -14 LUFS), music 18-25 dB under it or none.
12. **Low-friction CTA:** cart, link in bio or a comment keyword with a real deliverable behind it.

Frontier fixes what typical AI-avatar shorts get wrong, automatically: illegal health claims, AI "experts" with fake credentials, fabricated testimonials and before/afters, the product appearing too late, captions taken from speech recognition (misspelt brand names), continuity slips (props appearing and vanishing), and missing AI/ad disclosure.

## 2. Writer rules

- Word budget: words = seconds x 2.6 (DE) / 2.8 (EN); 30 s ~ 75-85 words, 45 s ~ 115-125, 60 s ~ 150-165.
- Sentences mostly 2-9 words; fragments allowed for rhythm ('Every morning.' 'You weren't.'). One sentence = one clip.
- Use exact numbers and units in tips (half a litre, one teaspoon, 10 minutes) - specificity sells and gets saved.
- Every free tip must be safe, true and doable with household items; fact-check before voice.
- Write 5-10 hook variants per body that differ in VISUAL CONCEPT, not just wording (ad platforms cluster look-alike openings into one ad).
- Name the product's brand exactly as on the product card; add an IPA pronunciation for the TTS.
- Benefits = product-card facts and authorised claims only; feelings/habits over outcomes ('my morning ritual', 'feels lighter' only as non-health sensory language).
- The product's mechanism sentence reuses the vocabulary just taught in the tip.
- One CTA family per video in paid cuts; organic may stack buy + follow.
- Localise idiomatically; never calque English.

**Word budget** (spoken words, audio tags excluded; English, other languages × factor):

| Length | Words (EN) | en | de | cs | pl | es | fr |
|---|---|---|---|---|---|---|---|
| 15 s | 36-42 | 36-42 | 32-38 | 31-36 | 31-36 | 34-40 | 34-40 |
| 20 s | 50-56 | 50-56 | 45-50 | 42-48 | 42-48 | 48-53 | 48-53 |
| 30 s | 75-85 | 75-85 | 68-76 | 64-72 | 64-72 | 71-81 | 71-81 |
| 45 s | 115-125 | 115-125 | 104-112 | 98-106 | 98-106 | 109-119 | 109-119 |
| 60 s | 150-165 | 150-165 | 135-148 | 128-140 | 128-140 | 142-157 | 142-157 |
| 75 s | 188-206 | 188-206 | 169-185 | 160-175 | 160-175 | 179-196 | 179-196 |

Beats are whole sentences (a cut never lands mid-sentence). Hook ≤ 3 s spoken; talk beats 3-12 s; non-talk beats 2-6 s. Numbers are spelled out for the voice. ElevenLabs v4 audio tags, at most three per script and never two in one beat: `[excited]`, `[laughs softly]`, `[whispers]`, `[sighs]`, `[curious]`, `[warmly]`, `[playfully]`, `[confident]`, `[surprised]`, `[chuckles]`, `[serious]`, `[short pause]`.

## 3. Formats

### 3.1 Which format for which product

`auto` ranks formats per product: the analysed product card's own suggestions, this picker, the product kind, how much it sells on visual proof (a product that sells on what you can *see* gets demo/POV formats, not a talking testimonial), the regulated category and the budget tier. Formats marked *avoid* for a regulated category are never picked; *caution* ones only when nothing safer fits.

| Product type | First choice | Also | Note |
|---|---|---|---|
| Supplements, functional food & drinks (EU) | `free_tip_upgrade` | `routine_stack`, `old_school_shortcut`, `faq_objection` | Authorised claims only (G02); no metaphor organs, no credentials, no body results |
| Cosmetics, skincare, haircare | `pov_hands_demo` | `routine_stack`, `stop_doing`, `not_x_not_y`, `reframe_villain` | Cosmetic claims only; no skin before/after |
| Cleaning & household | `result_first` | `stop_doing`, `side_by_side`, `visual_metaphor`, `old_school_shortcut`, `skit_two` | Performance results from real footage |
| Kitchen tools & cookware | `pov_hands_demo` | `stop_doing`, `side_by_side`, `old_school_shortcut` | Satisfying hands + foley |
| Food, snacks, coffee | `free_tip_upgrade` | `routine_stack`, `pov_hands_demo`, `old_school_shortcut` | Exact recipes, save card |
| Gadgets & electronics | `unboxing` | `numbered_list`, `pov_hands_demo`, `faq_objection`, `board_explainer` | Real screen captures for any UI |
| Software, apps, SaaS | `reframe_villain` | `board_explainer`, `numbered_list`, `price_math`, `faq_objection` | SCREEN_DEMO, never generated UI |
| Car care, tools, DIY | `spot_the_signs` | `stop_doing`, `result_first`, `side_by_side` | Mechanic / DIY dad personas |
| Garden & plants | `spot_the_signs` | `old_school_shortcut`, `routine_stack`, `who_its_for` |  |
| Pet products | `routine_stack` | `pov_hands_demo`, `skit_two`, `who_its_for` | No vet or pet-health claims |
| Fashion & accessories | `who_its_for` | `unboxing`, `numbered_list`, `routine_stack` |  |
| Gifts & seasonal | `who_its_for` | `unboxing`, `price_math` | Real shipping deadlines only |
| Fitness equipment & activewear | `callout_goal` | `numbered_list`, `stop_doing` | Performance goals, never body transformations |
| Refills, reusables, subscriptions | `price_math` | `side_by_side`, `faq_objection` | Real numbers only |
| Courses & info products | `board_explainer` | `numbered_list`, `reframe_villain`, `faq_objection` | No income promises |
| Finance tools (non-advice) | `board_explainer` | `price_math`, `faq_objection` | G18 regulated category |
| Organisation & home decor | `callout_goal` | `result_first`, `routine_stack` |  |
| Anything with an invisible problem | `visual_metaphor` | `reframe_villain`, `board_explainer` | Metaphor = illustration, tagged |

### 3.2 The formats

Beat plans exist for 20, 30, 45 and 60 s in `library.json` (`formats[].lengths`); the 45 s plan is shown. Roles: `hook`, `problem`, `proof`, `value`, `mechanism`, `product`, `offer`, `cta`, `transition`. Shot = the grammar in section 5.

#### `free_tip_upgrade` — Free Tip -> Upgrade

Reciprocity first: the viewer gets a real, doable tip and watches it being done. The product is then framed as the faster/easier version of something the viewer already accepted, never as a replacement ('this helps... but').

- **Best for:** consumables & food/drink; supplements (authorised claims only); cleaning products; skincare/haircare (cosmetic claims); kitchen tools; garden & pet care; tools (free technique -> tool that does it better); software (manual trick -> app automates it)
- **Avoid for:** products with no believable free alternative; one-off big-ticket purchases
- **Risk:** high in health/supplements (claims linter mandatory), low elsewhere. **Regulated:** supplement: caution, medical_device: avoid, finance: avoid, other: caution. **Kinds:** physical. **Visual proof:** 0.5. **Talking share:** 60 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | hook | 3 | ACTION_TALK | Frame 0 mid-action with the proof object in hand; one-line claim; speech at frame 0-3. |
| 2 | problem | myth | 6 | TALK | 'Not {fix1}, not {fix2}' with generic unbranded items on a board held to the lens. |
| 3 | value | value_steps (1/2) | 6 | ACTION_VO | 3-5 steps with exact numbers, one clip per step, keyframes chained so the state progresses; 1-2 talking clips… |
| 4 | value | value_steps (2/2) | 6 | HANDS_BROLL | 3-5 steps with exact numbers, one clip per step, keyframes chained so the state progresses; 1-2 talking clips… |
| 5 | mechanism | why_it_works | 5 | TALK | 1-2 TRUE, simple reasons (fact-checked), holding the tip's result (mug, cloth, finished object). |
| 6 | transition | bridge | 3 | ACTION_TALK | 'But if you want it {faster/easier/every day without effort}:' - free hand brings the product up from below… |
| 7 | product | product_reveal | 4 | TALK_PRODUCT | Name + one USP; 0.8-1.2 s real-label macro on the name drop. |
| 8 | product | product_why | 7 | TALK_PRODUCT | 2-3 product-card facts in the same vocabulary as the tip; 1 use insert (scoop, spray, click). |
| 9 | cta | cta | 5 | TALK_PRODUCT | Where to buy + follow-for-more-tips; loop line optional. |

Hooks: "This is what {problem} looks like. [proof object in hand]" · "The best {category} for {problem} isn't {fix1}. And it's definitely not {fix2}." · "{number} kitchen-drawer things that help with {problem} - and the one worth paying for."

CTA: "Link to {product} is in my bio - follow for the next trick." · "Tap the orange cart if you want the shortcut; the free version stays free."

#### `spot_the_signs` — Spot the Signs (rule of three)

Three visible proofs with the same sentence make the viewer self-check ('I have that too') and predict the pattern; the myth-bust then opens the loop.

- **Best for:** car care (tyre wear, swirl marks, foggy headlights); home (limescale, grout, worn seals); plants (yellow leaves); pets (matted fur, dull coat - non-medical); clothing & shoes (pilling, odour); tech (battery wear, dust in vents); haircare (split ends - cosmetic)
- **Avoid for:** medical symptoms of any kind; body fat/weight
- **Risk:** medium; must stay on objects/spaces or cosmetic signs - never diagnose a body. **Regulated:** supplement: avoid, food: caution, cosmetic: caution, medical_device: avoid, finance: caution, other: caution. **Kinds:** physical, service. **Visual proof:** 0.7. **Talking share:** 44 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | sign_1 | 2 | ACTION_TALK | Presenter examines sign 1 on the object; fast in-clip push-in to an extreme close-up of the proof by 1.5 s. |
| 2 | problem | sign_2 | 2 | ACTION_VO | Different object/angle, same sentence + 'too'. |
| 3 | problem | sign_3 | 3 | ACTION_TALK | 'And this right here is {problem} as well.' Push-in. |
| 4 | problem | myth | 7 | TALK | Usual fixes on a board (generic): 'and the fix isn't {fix1}, not {fix2}'. |
| 5 | value | fix_demo (1/2) | 6 | ACTION_VO | Product (or tip+product) applied step by step on the same objects; foley on every action. |
| 6 | value | fix_demo (2/2) | 6 | HANDS_BROLL | Product (or tip+product) applied step by step on the same objects; foley on every action. |
| 7 | proof | result | 6 | SPLIT | Same object, same framing, after. |
| 8 | product | product_why | 8 | TALK_PRODUCT | Why it works on all three signs; name + label insert. |
| 9 | cta | cta_loop | 5 | TALK_PRODUCT | CTA, then loop line back to sign 1: '...and this isn't {problem} anymore.' |

Hooks: "This is {problem}. [points at sign 1]" · "If your {object} looks like this, it's already {problem}." · "Three signs your {object} needs {task} - number three surprises everyone."

CTA: "Comment {keyword} if you found sign number three on yours." · "{product} is linked in my bio - follow for the next one."

#### `not_x_not_y` — Not X, Not Y (myth board)

Naming and showing what the viewer already tried makes them feel understood, then the negation list opens a loop: 'then what is it?'

- **Best for:** crowded categories with many tried fixes; cleaning agents; skincare & haircare; coffee & drinks; sleep accessories (non-medical); productivity apps; pet food; phone accessories
- **Avoid for:** comparisons against a named competitor
- **Risk:** medium; rejected items must be generic, statements fair and true. **Regulated:** supplement: caution, medical_device: caution, finance: caution. **Kinds:** physical, digital, app, service. **Visual proof:** 0.5. **Talking share:** 56 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | hook_board | 3 | TALK | Presenter holds a board with 2-3 generic common fixes toward the lens: 'The best thing for {problem} isn't… |
| 2 | problem | negation_3 | 3 | ACTION_TALK | '...and definitely not {fix3}.' Sets the board down on the last word (acted pivot). |
| 3 | problem | why_they_fail | 6 | TALK | One fair, true line per item with a 1 s macro of each (no trademarks). |
| 4 | mechanism | reveal_approach | 4 | TALK_PRODUCT | 'What actually works is {mechanism}.' Product already on the table. |
| 5 | proof | demo (1/2) | 6 | ACTION_VO | Use the product, 3-4 steps, foley. |
| 6 | proof | demo (2/2) | 6 | HANDS_BROLL | Use the product, 3-4 steps, foley. |
| 7 | proof | proof | 5 | HANDS_BROLL | Result on the object (real footage if performance is claimed). |
| 8 | product | product_why | 7 | TALK_PRODUCT | Name, USP, label insert. |
| 9 | cta | cta | 5 | TALK_PRODUCT | Buy + follow. |

Hooks: "The best fix for {problem} isn't {fix1}. Not {fix2}. And definitely not {fix3}." · "Stop buying {fix1} for {problem}. Here's what actually works." · "Not {fix1}. Not {fix2}. This."

CTA: "{product}: link in bio. Follow for the next myth." · "Tap the cart below - and tell me which of the three you tried."

#### `visual_metaphor` — Make the Invisible Visible (metaphor prop)

A big, strange, physical prop at frame 0 is a pattern interrupt; it makes an invisible problem concrete and lets the product be the hero of the payoff shot.

- **Best for:** water/air filters; drain & pipe cleaners; detergents (fibres); cosmetic skincare (pores, makeup residue); software & apps (tangled cables = chaos); finance tools (leaky bucket = fees); storage/organisation; insulation & energy savers
- **Avoid for:** organs, disease, weight loss; anything where the metaphor overstates the effect
- **Risk:** medium-high; metaphor must not imply disease or impossible product performance. **Regulated:** supplement: avoid, food: caution, cosmetic: caution, medical_device: avoid, finance: caution, other: caution. **Kinds:** physical, digital, app, service. **Visual proof:** 0.8. **Talking share:** 43 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | metaphor_hook | 3 | METAPHOR_PROP | Prop fills lower 60% of frame, face upper third, eyes open; first 'normal fix' item dropped in while speaking. |
| 2 | problem | usual_fixes_fail | 4.5 | METAPHOR_PROP | Remaining usual fixes go in and sit uselessly on top; 'and it still won't {fix the problem}'. |
| 3 | proof | payoff_ecu | 4.5 | METAPHOR_PROP | 'Let me show you what {product} does.' Starts pouring/applying the product; in-clip push-in past the mouth. |
| 4 | value | how_to_use (1/3) | 4.5 | ACTION_VO | Real use in the real setting (kitchen, bathroom, desk), 3-4 steps, chest-level framing + macros. |
| 5 | value | how_to_use (2/3) | 4.5 | HANDS_BROLL | Real use in the real setting (kitchen, bathroom, desk), 3-4 steps, chest-level framing + macros. |
| 6 | value | how_to_use (3/3) | 4.5 | ACTION_VO | Real use in the real setting (kitchen, bathroom, desk), 3-4 steps, chest-level framing + macros. |
| 7 | proof | what_you_notice (1/2) | 7 | SELFIE | Benefit cascade of 3 short, substantiated outcomes; echo the hook phrase; hero object held to the lens. |
| 8 | proof | what_you_notice (2/2) | 6.5 | TALK_PRODUCT | Benefit cascade of 3 short, substantiated outcomes; echo the hook phrase; hero object held to the lens. |
| 9 | cta | cta | 6 | SELFIE | Keyword CTA tied to a real deliverable + follow. |

Hooks: "You can {fix1}, {fix2}, {fix3} - and it still won't touch this. [prop full of {problem matter}]" · "This is what's inside your {object} right now. [clear prop]" · "This is your {budget/inbox/pipe} after one month. [leaky bucket / tangled cables]"

CTA: "Comment {keyword} and I'll send you the routine." · "{product} is in my bio. Save this for later."

#### `reframe_villain` — It's Not X, It's Y (hidden cause)

Contrarian reframe + a hidden, specific villain removes blame from the viewer and gives a new reason to buy something different.

- **Best for:** coffee & kitchen ('it's your water, not your beans'); tech ('it's storage, not your phone'); lawn & garden ('compacted soil, not thirst'); car care; laundry ('it's the residue, not the detergent'); sleep accessories ('it's light, not your pillow'); cosmetic skincare ('it's your cleanser'); productivity apps
- **Avoid for:** health conditions; claims you can't prove
- **Risk:** medium; the named cause must be true and substantiated (no hormone/disease villains for supplements). **Regulated:** supplement: avoid, food: caution, cosmetic: caution, medical_device: avoid, finance: caution, other: caution. **Kinds:** physical, digital, app, service. **Visual proof:** 0.4. **Talking share:** 67 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | reframe | 2 | ACTION_TALK | Presenter physically grabs/points at {object}: 'Your {X} isn't the problem.' |
| 2 | problem | why_fixes_miss | 6 | TALK | Same keyframe, jump cut: '{Y} is.' |
| 3 | mechanism | proof_of_cause | 5 | HANDS_BROLL | Simple true test that shows Y (strip test, light test, residue on white cloth). |
| 4 | value | free_fix (1/2) | 4 | ACTION_VO | Free first step that tackles Y. |
| 5 | value | free_fix (2/2) | 4 | HANDS_BROLL | Free first step that tackles Y. |
| 6 | transition | bridge | 3 | TALK | 'That helps. But to fix {Y} at the source...' |
| 7 | product | product_reveal | 5 | TALK_PRODUCT | Name + label insert. |
| 8 | product | product_how | 11 | TALK_PRODUCT | Mechanism in the same vocabulary as the villain; 1-2 use inserts. |
| 9 | cta | cta | 5 | TALK_PRODUCT | Buy + follow. |

Hooks: "Your {object} isn't the problem. {cause} is." · "It's not your {X}. It's your {Y}. Let me prove it." · "If {result} never lasts, you're fixing the wrong thing."

CTA: "{product} - link in my bio." · "Tap the cart below and fix {cause} for good."

#### `callout_goal` — If This Is You (call-out + goal)

A conditional call-out filters the audience; showing state A and the desired state B in one frame with a deadline creates urgency; the curiosity gap ('one thing most people don't know') carries to the product.

- **Best for:** home organisation; garden; car detailing; wardrobe & shoe care; language/learning apps (skill goal); fitness equipment (performance goal, not body); budgeting apps (savings goal); hobby kits
- **Avoid for:** body transformations; weight loss
- **Risk:** medium; A/B states must be objects/spaces/skills, never bodies. **Regulated:** supplement: avoid, food: caution, cosmetic: caution, medical_device: avoid, finance: caution, other: caution. **Kinds:** physical, digital, app, service. **Visual proof:** 0.5. **Talking share:** 56 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | callout_A | 2 | ACTION_TALK | Both states in one frame (messy drawer left, organised right); presenter points at A: 'If your {object} looks… |
| 2 | problem | desire_B | 3.5 | ACTION_TALK | Arm swings to B: '...and you want it to look like this before {deadline},' - jump cut/tighter framing. |
| 3 | problem | curiosity_gap | 3.5 | TALK | '...it all starts with one thing most {audience} don't know.' |
| 4 | value | the_one_thing (1/2) | 5.5 | ACTION_VO | Technique demonstrated, exact numbers. |
| 5 | value | the_one_thing (2/2) | 5.5 | HANDS_BROLL | Technique demonstrated, exact numbers. |
| 6 | proof | what_it_changes | 4 | TALK | True, concrete effect. |
| 7 | transition | bridge | 3 | ACTION_TALK | 'That alone helps - but this makes it {faster/easier}': product comes up from below frame. |
| 8 | product | product | 12 | TALK_PRODUCT | Name, how it gets you to B, 1-2 use inserts. |
| 9 | cta | cta_deadline | 6 | TALK_PRODUCT | CTA + deadline echo (only real deadlines: shipping, season). |

Hooks: "If your {object} looks like this... and you want it to look like this before {deadline}..." · "{audience} with a {object} like this: listen up." · "From this to this in one weekend - it starts with one thing."

CTA: "Link in bio - start before {deadline}." · "Comment {keyword} and I'll send the checklist."

#### `stop_doing` — Stop Doing This (mistakes)

Negative framing + catching the viewer in the act is a strong pattern interrupt; each mistake is a mini-loop; the product is the right tool for the right way.

- **Best for:** skincare application; knives & cookware; cleaning methods; car care; laundry; phone/battery charging; coffee brewing; plant watering; pet feeding; software habits
- **Avoid for:** medical advice
- **Risk:** low-medium; consequences must be true. **Regulated:** supplement: caution, medical_device: caution, finance: caution. **Kinds:** physical, digital, app, service. **Visual proof:** 0.7. **Talking share:** 37 %. **Captions:** punch.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | catch_mistake | 2.5 | ACTION_TALK | Presenter stops/snatches the wrong action mid-move: 'Stop {doing X}.' |
| 2 | problem | consequence | 4 | HANDS_BROLL | Show the true consequence on the object. |
| 3 | problem | mistake_2 | 5 | ACTION_VO | Second mistake, quick. |
| 4 | problem | mistake_3 | 5 | ACTION_VO | Third mistake (strongest last). |
| 5 | value | do_this_instead (1/2) | 6 | ACTION_VO | The right way, with the product as the tool. |
| 6 | value | do_this_instead (2/2) | 6 | HANDS_BROLL | The right way, with the product as the tool. |
| 7 | product | product | 11 | TALK_PRODUCT | Why this tool makes the right way easy. |
| 8 | cta | save_cta | 5.5 | TALK_PRODUCT | 'Save this' + where to buy. |

Hooks: "Stop {doing X}. You're ruining your {object}." · "If you {do X}, you need to see this." · "3 {category} mistakes almost everyone makes - number 2 is the sneaky one."

CTA: "Save this so you don't forget. {product} is in my bio." · "Send this to someone who still {does X}."

#### `numbered_list` — 3 Things / 3 Reasons

A number promises a finite payoff; one cut and one number badge per point keep pace; the strongest point (product-specific) goes last.

- **Best for:** considered purchases; gadgets & appliances; software/apps; mattresses & furniture; backpacks & luggage; courses/info products; tools; cosmetics
- **Avoid for:** impulse products that need a demo first
- **Risk:** low. **Regulated:** medical_device: caution, finance: caution. **Kinds:** physical, digital, app, service. **Visual proof:** 0.3. **Talking share:** 80 %. **Captions:** punch.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | hook_number | 3 | TALK | Number card + line; presenter holds up fingers or the product. |
| 2 | value | point_1 | 10 | TALK | Number badge '1'; one proof insert. |
| 3 | value | point_2 (1/2) | 4.5 | ACTION_VO | Badge '2'; demo insert. |
| 4 | value | point_2 (2/2) | 4.5 | HANDS_BROLL | Badge '2'; demo insert. |
| 5 | product | point_3 | 9 | TALK_PRODUCT | Badge '3'; the product-specific reason. |
| 6 | value | bonus | 3 | TALK | Bonus point or open loop ('number 4 in part 2'). |
| 7 | product | product_wrap | 6 | TALK_PRODUCT | Name + offer. |
| 8 | cta | cta | 5 | TALK_PRODUCT | Buy + follow for part 2. |

Hooks: "3 things I'd tell anyone buying a {category}." · "3 reasons {audience} are switching to {category} - number 3 is the one nobody talks about." · "Before you buy a {category}, check these 3 things."

CTA: "Comment {keyword} for number 4." · "{product} is linked in my bio."

#### `pov_hands_demo` — POV Hands Demo (ASMR)

Products that sell on visual proof underperform as talking heads. Satisfying hands-only action + ASMR foley needs no lipsync, so it is the cheapest realistic format.

- **Best for:** gadgets; kitchen tools; cosmetics texture; cleaning tools; crafts & stationery; desk accessories; food & snacks; anything that sells on visual/tactile proof
- **Avoid for:** products with nothing to see
- **Risk:** low. **Regulated:** medical_device: caution, finance: avoid. **Kinds:** physical. **Visual proof:** 1.0. **Talking share:** 28 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | pov_hook | 2.5 | HANDS_BROLL | First satisfying action at frame 0 + POV text card ('POV: you finally found...'); first sound is the action… |
| 2 | value | old_way | 4 | HANDS_BROLL | The annoying old way, one shot. |
| 3 | product | product_in | 4 | PRODUCT_HERO | Unpack/set up; real packshot. |
| 4 | value | use_sequence (1/3) | 5.5 | HANDS_BROLL | 3-5 satisfying steps, cut on each action, foley forward, minimal VO. |
| 5 | value | use_sequence (2/3) | 5.5 | ACTION_VO | 3-5 satisfying steps, cut on each action, foley forward, minimal VO. |
| 6 | value | use_sequence (3/3) | 5.5 | HANDS_BROLL | 3-5 satisfying steps, cut on each action, foley forward, minimal VO. |
| 7 | proof | result | 5 | HANDS_BROLL | Result macro. |
| 8 | proof | face_verdict | 6 | TALK_PRODUCT | Persona's one-line verdict (feature, not fake experience). |
| 9 | cta | cta | 7 | TALK_PRODUCT | Cart/bio CTA with arrow. |

Hooks: "POV: you finally found a {category} that actually {does task}." · "[sound only: satisfying click/pour] Wait for it." · "The most satisfying way to {task}."

CTA: "Orange cart below." · "Link in bio - save this for later."

#### `unboxing` — Unboxing / First Use

Anticipation (the box) + reveal + first use is a natural three-act; ASMR packaging sound and real contents build trust.

- **Best for:** gifts; gadgets; subscription boxes; beauty sets; kits & bundles; premium packaging; collectibles
- **Avoid for:** plain-packaged commodities
- **Risk:** low; never invent contents - only what the product card/photos show. **Regulated:** medical_device: caution, finance: avoid. **Kinds:** physical. **Visual proof:** 0.8. **Talking share:** 28 %. **Captions:** editorial. **Needs:** packaging.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | hook_box | 2.5 | ACTION_TALK | Box slides/slams into frame or presenter shakes it at the lens + line. |
| 2 | value | open | 5 | HANDS_BROLL | Tape, lid, tissue - ASMR foley; real packaging only. |
| 3 | value | whats_inside (1/2) | 5 | HANDS_BROLL | Items one by one, each named; product-card list. |
| 4 | value | whats_inside (2/2) | 5 | PRODUCT_HERO | Items one by one, each named; product-card list. |
| 5 | proof | first_use (1/2) | 5.5 | ACTION_VO | First real use. |
| 6 | proof | first_use (2/2) | 5.5 | ACTION_VO | First real use. |
| 7 | proof | verdict | 7 | TALK_PRODUCT | Who it's for, what stood out (features). |
| 8 | offer | offer | 4 | TEXT_CARD | Real price/bundle card from the product card. |
| 9 | cta | cta | 5.5 | TALK_PRODUCT | Where to get it. |

Hooks: "Everything inside the {product} - and the one thing nobody mentions." · "I wasn't expecting this inside a {price} {category}." · "Unboxing the {category} everyone keeps asking about."

CTA: "Link in bio - it ships before {deadline}." · "Tap the cart to see the full set."

#### `side_by_side` — Side by Side (honest comparison)

Same test, two items, one frame: the viewer judges with their own eyes. Spec/attribute comparisons are safe to illustrate; performance comparisons must be real.

- **Best for:** cleaning cloths & sponges; knives & pans; chargers & cables; filters; phone cases; detergents; pet food (ingredient lists); anything with a measurable difference
- **Avoid for:** no real test footage and no spec difference
- **Risk:** medium-high; performance results need real footage; compare to 'generic/typical', never a named brand. **Regulated:** supplement: avoid, food: caution, cosmetic: caution, medical_device: avoid, finance: caution, other: caution. **Kinds:** physical. **Visual proof:** 0.9. **Talking share:** 60 %. **Captions:** punch. **Needs:** real_test_footage.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | hook_split | 3 | SPLIT | Two items, same condition, split frame: 'Same price. |
| 2 | transition | setup | 5 | TALK | Fair setup explained (same amount, same time). |
| 3 | proof | round_1 (1/2) | 4.5 | SPLIT | Test round 1 (real footage for results). |
| 4 | proof | round_1 (2/2) | 4.5 | HANDS_BROLL | Test round 1 (real footage for results). |
| 5 | proof | round_2 | 6 | SPLIT | Round 2 or attribute card (size, ingredients, warranty). |
| 6 | proof | verdict | 8 | TALK_PRODUCT | Winner + the one attribute that explains it. |
| 7 | offer | product_offer | 8 | TALK_PRODUCT | Name, price, where. |
| 8 | cta | cta | 6 | TALK_PRODUCT | CTA. |

Hooks: "Same price. Same {task}. Watch the difference." · "Cheap {category} vs this one - I tested them side by side." · "Left: what most people buy. Right: the one built for {task}."

CTA: "Link to the winner in my bio." · "Tap the cart for the right one."

#### `result_first` — Result First, Then How

Showing the end state first answers 'is it worth watching?' instantly; the rewind turns the rest into a how-to with the product as the key step.

- **Best for:** cleaning (oven, grout, car interior); organising; DIY & repair; car detailing; cooking (finished dish); crafts; garden; home decor
- **Avoid for:** people's bodies/skin/hair transformations
- **Risk:** medium; objects/food/spaces only; honest timing. **Regulated:** supplement: avoid, cosmetic: avoid, medical_device: avoid, finance: avoid, other: caution. **Kinds:** physical, service. **Visual proof:** 1.0. **Talking share:** 27 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | result_hook | 3 | PRODUCT_HERO | The finished result in a hero shot (real footage if it claims performance) + 'This took {time} and one… |
| 2 | problem | rewind_before | 3 | HANDS_BROLL | Rewind effect to the before state. |
| 3 | value | steps (1/4) | 5 | ACTION_VO | Step by step, one clip per step, 1-2 talking beats. |
| 4 | value | steps (2/4) | 5 | HANDS_BROLL | Step by step, one clip per step, 1-2 talking beats. |
| 5 | value | steps (3/4) | 5 | ACTION_VO | Step by step, one clip per step, 1-2 talking beats. |
| 6 | value | steps (4/4) | 5 | HANDS_BROLL | Step by step, one clip per step, 1-2 talking beats. |
| 7 | product | product_moment | 6 | TALK_PRODUCT | The step where the product matters; name + label. |
| 8 | proof | result_again (1/2) | 3.5 | HANDS_BROLL | Result + reaction insert. |
| 9 | proof | result_again (2/2) | 3.5 | REACTION | Result + reaction insert. |
| 10 | cta | cta | 6 | TALK_PRODUCT | CTA. |

Hooks: "This took {time} and one {category}. Here's how." · "Before you scroll: this was {before state} 20 minutes ago." · "You won't believe what this {object} looked like this morning."

CTA: "Save this for your next {task}." · "{product} is in my bio."

#### `routine_stack` — My Routine (product in the flow)

Routine content is high-save, low-skepticism; the product appears as one natural step among others, which feels like a recommendation rather than an ad.

- **Best for:** coffee & breakfast; skincare & haircare (cosmetic); supplements (no efficacy claims); planners & stationery; tech accessories; pet care; cleaning routines; fitness gear; meal prep
- **Avoid for:** products needing proof of performance
- **Risk:** medium; character demo only - no first-person result claims by the AI persona. **Regulated:** medical_device: caution, finance: caution. **Kinds:** physical, app. **Visual proof:** 0.6. **Talking share:** 73 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | hook_routine | 3 | SELFIE | Mid-routine moment + line. |
| 2 | value | step_1 | 6 | ACTION_VO | Step 1 (non-product). |
| 3 | product | step_2_product | 9 | TALK_PRODUCT | Product step; label visible; 1 use insert. |
| 4 | value | step_3 | 6 | ACTION_VO | Step 3. |
| 5 | product | why_it_fits | 9.5 | SELFIE | Why the routine works (facts, convenience), not 'it changed my life'. |
| 6 | product | product_recap | 6 | TALK_PRODUCT | Name + where. |
| 7 | cta | cta | 5.5 | SELFIE | Save + buy. |

Hooks: "My {time of day} routine in {number} steps - step 2 does the heavy lifting." · "The {number}-minute {time of day} routine that's easy to stick to." · "Everything I do before {event}, in order."

CTA: "Save this routine. {product} is in my bio." · "Comment {keyword} for the checklist."

#### `old_school_shortcut` — Old-School Way -> Modern Shortcut

Nostalgia + grandparent authority (wisdom, not credentials) makes the method feel proven; the product is the same principle without the effort.

- **Best for:** food & baking; cleaning & laundry (stains); garden; kitchen gadgets; tea & coffee; natural cosmetics (cosmetic claims); crafts; home care (wood, leather)
- **Avoid for:** medical folk remedies
- **Risk:** low-medium; old remedies must be safe and true (no folk medicine). **Regulated:** supplement: caution, cosmetic: caution, medical_device: avoid, finance: avoid, other: caution. **Kinds:** physical, app. **Visual proof:** 0.6. **Talking share:** 49 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | nostalgic_hook | 3 | ACTION_TALK | Grandparent persona doing the old method in a vintage kitchen/shed + line. |
| 2 | value | old_way (1/2) | 6 | ACTION_VO | Old method demonstrated with exact amounts. |
| 3 | value | old_way (2/2) | 6 | HANDS_BROLL | Old method demonstrated with exact amounts. |
| 4 | mechanism | why_it_worked | 5 | TALK | The true principle behind it. |
| 5 | transition | no_time_bridge | 3 | TALK | 'But who has {time} for that today?' |
| 6 | product | product_shortcut | 8 | TALK_PRODUCT | Same principle, packed into {product}. |
| 7 | product | product_use (1/2) | 4 | HANDS_BROLL | Fast modern use, contrast with the old way. |
| 8 | product | product_use (2/2) | 4 | ACTION_VO | Fast modern use, contrast with the old way. |
| 9 | cta | cta | 6 | TALK_PRODUCT | CTA with warmth ('tell your grandma'). |

Hooks: "My grandmother did {task} like this. She was right." · "Before {product category} existed, people did this." · "This 70-year-old trick still beats most {category}."

CTA: "Link in bio - and save Grandma's way too." · "Send this to someone who still does it the old way."

#### `board_explainer` — How It Actually Works (board explainer)

A whiteboard or cutaway prop makes the presenter the teacher; understanding the mechanism makes the product's difference obvious and justifies the price.

- **Best for:** appliances & filters (how layers work); software/SaaS; personal-finance tools (no return promises); mattresses & ergonomics; insulation & energy; tools; courses; B2B products
- **Avoid for:** health mechanisms (hormone/organ mechanisms)
- **Risk:** medium; explainer must not claim credentials; diagrams = real rendered text. **Regulated:** supplement: avoid, food: caution, cosmetic: caution, medical_device: caution, other: caution. **Kinds:** physical, digital, app, service. **Visual proof:** 0.2. **Talking share:** 84 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | hook_question | 3 | TALK | At a whiteboard/prop: bold question or wrong belief. |
| 2 | problem | common_belief | 5 | TALK | What most people think (drawn/pointed). |
| 3 | mechanism | how_it_works (1/2) | 7 | TALK | 2-3 steps with a locally rendered diagram + cutaway inserts. |
| 4 | mechanism | how_it_works (2/2) | 7 | TEXT_CARD | 2-3 steps with a locally rendered diagram + cutaway inserts. |
| 5 | mechanism | so_what | 6 | TALK | What that means for the viewer. |
| 6 | product | product_applied | 11 | TALK_PRODUCT | Product as the applied version; screen demo for software. |
| 7 | cta | cta | 6 | TALK_PRODUCT | CTA. |

Hooks: "Here's what actually happens inside a {object} - and why most {category} get it wrong." · "Everyone thinks {belief}. Let me draw what really happens." · "Why does {problem} happen? One drawing."

CTA: "Link in bio if you want the one built this way." · "Comment {keyword} and I'll send the diagram."

#### `skit_two` — Two-Character Skit

Conflict + humour + a reveal; the second character mirrors the viewer's doubt and 'converts' on screen.

- **Best for:** household & cleaning; gadgets; pet products; food & snacks; apps; travel accessories; couple/roommate/neighbour everyday frustrations
- **Avoid for:** health efficacy; testimonial-style claims
- **Risk:** medium; clearly scripted skit, never framed as a real customer; no minors. **Regulated:** supplement: caution, medical_device: avoid, finance: caution. **Kinds:** physical, digital, app, service. **Visual proof:** 0.6. **Talking share:** 33 %. **Captions:** punch. **Needs:** second_character.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | conflict_hook | 3 | TWO_SHOT | B does the wrong thing / complains; A reacts with a line. |
| 2 | problem | escalation | 6 | TWO_SHOT | Problem gets worse, comic beat. |
| 3 | product | reveal | 4 | TWO_SHOT | A produces {product}: 'Use this.' |
| 4 | proof | demo (1/2) | 5.5 | HANDS_BROLL | Product in action while B watches; reaction inserts. |
| 5 | proof | demo (2/2) | 5.5 | REACTION | Product in action while B watches; reaction inserts. |
| 6 | proof | punchline | 6 | TWO_SHOT | B converted / joke button. |
| 7 | product | to_camera | 9 | TALK_PRODUCT | A to camera: what it is, why. |
| 8 | cta | cta | 6 | TALK_PRODUCT | CTA, optional B cameo. |

Hooks: "Why does our {object} always {problem}? - Because you keep doing THIS." · "[B is doing it wrong] A: 'Please stop.'" · "My {partner/roommate} spent {time} on {task}. I spent 30 seconds."

CTA: "Tag the person who needs this." · "{product} is in my bio."

#### `faq_objection` — Answer the Doubt (FAQ / objection)

Meeting the doubt head-on and saying who it's NOT for builds credibility; good as the second video in a sequence.

- **Best for:** anything with a known objection: price, 'does it work', size/fit, taste, compatibility, subscription/cancel, safety facts; retargeting/2nd video for a product
- **Avoid for:** first-touch videos with no awareness
- **Risk:** low; question shown as an FAQ card or a REAL comment supplied by the user - never a fabricated comment. **Regulated:** all ok. **Kinds:** physical, digital, app, service. **Visual proof:** 0.4. **Talking share:** 62 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | objection_hook | 2.5 | TEXT_CARD | FAQ card with the doubt + presenter: ''Is {product} worth {price}?' Let me show you.' |
| 2 | transition | acknowledge | 4 | TALK | Fair: never 'I had the same doubt' (an AI persona has no past) - use 'Fair question.' |
| 3 | proof | evidence_1 (1/2) | 5.5 | HANDS_BROLL | Demo or spec proof. |
| 4 | proof | evidence_1 (2/2) | 5.5 | SCREEN_DEMO | Demo or spec proof. |
| 5 | proof | evidence_2 (1/2) | 3.5 | TEXT_CARD | Numbers from the product card (cost per use, warranty, materials). |
| 6 | proof | evidence_2 (2/2) | 3.5 | TALK | Numbers from the product card (cost per use, warranty, materials). |
| 7 | value | not_for | 4 | TALK | Who it's NOT for (honesty). |
| 8 | offer | is_for_offer | 10.5 | TALK_PRODUCT | Who it IS for + real offer. |
| 9 | cta | cta | 6 | TALK_PRODUCT | CTA. |

Hooks: "'Is {product} worth {price}?' Honest answer." · "'Does it really work on {object}?' Let's check." · "The most common question about {product} - answered in 30 seconds."

CTA: "If you're the 'yes' person, link in bio." · "Ask your next question in the comments."

#### `green_screen` — Green-Screen Proof (real source)

A real external source behind the presenter borrows credibility; the presenter interprets it for the viewer.

- **Best for:** trend-jacking; products with real press/data/ratings; price drops on a real product page; apps with real metrics; B2B
- **Avoid for:** no real source available
- **Risk:** medium; only real screenshots the user supplies. **Regulated:** supplement: caution, food: caution, cosmetic: caution, medical_device: caution, finance: caution, other: caution. **Kinds:** physical, digital, app, service. **Visual proof:** 0.1. **Talking share:** 100 %. **Captions:** punch. **Needs:** real_source.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | hook_screenshot | 3 | GREEN_SCREEN | Presenter in front of the real screenshot, pointing: line. |
| 2 | proof | what_it_says | 9 | GREEN_SCREEN | Local zoom + highlight on the real text. |
| 3 | mechanism | what_it_means | 7 | GREEN_SCREEN | Interpretation for the viewer. |
| 4 | product | product_link | 11 | TALK_PRODUCT | How the product connects. |
| 5 | proof | proof_2 | 9 | GREEN_SCREEN | Second real source (spec sheet, real rating count). |
| 6 | cta | cta | 6 | TALK_PRODUCT | CTA. |

Hooks: "This is why everyone's suddenly buying {category}. [real screenshot]" · "Read this line. Then look at your {object}." · "{source} just said {fact}. Here's what it means for you."

CTA: "Link in bio." · "Comment {keyword} for the source."

#### `who_its_for` — Who This Is For (gift / match)

Identity match ('this is SO my dad') triggers sharing and tagging; each profile showcases one feature.

- **Best for:** gifts; seasonal products; hobby gear; kitchen & home; pet products; personalised items; tools; gadgets
- **Avoid for:** products that need a mechanism explanation
- **Risk:** low; deadlines must be real (shipping cut-off, season). **Regulated:** medical_device: caution, finance: caution. **Kinds:** physical, digital, app, service. **Visual proof:** 0.4. **Talking share:** 44 %. **Captions:** editorial.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | callout | 3 | TALK_PRODUCT | Product already in hand (or wrapped): 'If you know someone who {quirk}...' |
| 2 | value | profile_1 (1/2) | 4.5 | ACTION_VO | Profile 1 + the feature that fits. |
| 3 | value | profile_1 (2/2) | 4.5 | HANDS_BROLL | Profile 1 + the feature that fits. |
| 4 | value | profile_2 (1/2) | 4.5 | HANDS_BROLL | Profile 2 + feature. |
| 5 | value | profile_2 (2/2) | 4.5 | ACTION_VO | Profile 2 + feature. |
| 6 | value | profile_3 (1/2) | 3.5 | HANDS_BROLL | Profile 3 + feature. |
| 7 | value | profile_3 (2/2) | 3.5 | ACTION_VO | Profile 3 + feature. |
| 8 | offer | recap_price | 11 | TALK_PRODUCT | Recap + real price/offer card. |
| 9 | cta | cta_deadline | 6 | TALK_PRODUCT | Real deadline + tag CTA. |

Hooks: "If you know someone who {quirk}, this is their gift." · "Gift for the {audience} who has everything: this." · "Tag the person who {quirk}. They need this."

CTA: "Tag them. Link in bio - order by {deadline}." · "Tap the cart before {deadline}."

#### `price_math` — Do the Math (cost per use)

Concrete numbers reframe price as savings; the viewer does the math with you and feels smart.

- **Best for:** refills & reusables; subscriptions; premium durable goods; meal kits; software vs manual/agency cost; energy savers; bulk packs
- **Avoid for:** products more expensive per use with no other benefit
- **Risk:** medium; every number must come from the product card or user input; no fake savings or 'was' prices. **Regulated:** medical_device: caution, finance: caution. **Kinds:** physical, digital, app, service. **Visual proof:** 0.2. **Talking share:** 51 %. **Captions:** punch. **Needs:** price.

| # | Role | Beat | s | Shot | Notes |
|---|---|---|---|---|---|
| 1 | hook | hook_pile | 3 | ACTION_TALK | Presenter with a pile of disposables/receipts: 'You spend {price} a year on {thing}.' |
| 2 | problem | the_math (1/2) | 4.5 | TEXT_CARD | Math card, presenter points; numbers from inputs. |
| 3 | problem | the_math (2/2) | 4.5 | TALK | Math card, presenter points; numbers from inputs. |
| 4 | product | alternative | 7 | TALK_PRODUCT | The product. |
| 5 | product | product_math (1/2) | 4.5 | TEXT_CARD | Cost per use / break-even. |
| 6 | product | product_math (2/2) | 4.5 | HANDS_BROLL | Cost per use / break-even. |
| 7 | value | other_benefit (1/2) | 5.5 | HANDS_BROLL | The non-money benefit (less waste, time). |
| 8 | value | other_benefit (2/2) | 5.5 | TALK | The non-money benefit (less waste, time). |
| 9 | cta | cta | 6 | TALK_PRODUCT | CTA. |

Hooks: "You spend {price} a year on {thing} and never notice." · "This {object} costs {price}. Here's what it costs you per {use}." · "Let's do the math on {category} - it's not what you think."

CTA: "Link in bio - it pays for itself after {number} uses." · "Tap the cart and run your own math."

## 4. Hook library

Every hook does three things at once: a visual interrupt, a spoken line and an on-screen promise. Variants of one video must differ in the **visual concept**, not just the wording (ad platforms cluster look-alike openings into one ad).

| ID | Type | Visual (frame 0) | Spoken | On screen | Formats |
|---|---|---|---|---|---|
| H01 | proof_in_hand | Frame 0: presenter holds the problem object up to the lens, mid-gesture, eyes on camera;… | This is what {problem} looks like. | This is {problem} | free_tip_upgrade, spot_the_signs |
| H02 | deictic_this | Presenter pulls a strange object out of a container/prop and lifts it to the lens,… | This is what {product category} pulls out of your {object}. | Look what came out | visual_metaphor, free_tip_upgrade |
| H03 | rule_of_three | Three hard cuts, 2 s each: three different objects showing the same sign, each with a… | This is {problem}. This too. And this one? Also {problem}. | {problem}. Everywhere. | spot_the_signs |
| H04 | examine_closeup | Presenter shines a small torch / magnifier on the object; extreme close-up of the flaw by… | Look closely. See this? That's {problem}. | See this? | spot_the_signs, board_explainer |
| H05 | myth_board | Board with three generic everyday fixes held toward the lens at table height. | The best fix for {problem} isn't {fix1}, isn't {fix2}, and definitely not {fix3}. | Not {fix1}. Not {fix2}. | not_x_not_y, free_tip_upgrade |
| H06 | throw_away | Presenter drops a common fix into a bin / pushes it off the table edge. | Stop buying {fix1}. It's the wrong tool for {problem}. | Stop buying {fix1} | not_x_not_y, stop_doing |
| H07 | permission_then_but | Presenter drops 'good' items one by one into a clear prop full of the problem; nothing… | You can {fix1}, {fix2}, {fix3}... and it still won't fix {problem}. | Still not fixed? | visual_metaphor, free_tip_upgrade |
| H08 | contrarian_grab | Presenter physically grabs/taps the object everyone blames. | Your {object} isn't the problem. {cause} is. | It's not your {object} | reframe_villain |
| H09 | hidden_cause_test | Quick test strip / white cloth / light test revealing an invisible cause in 2 s. | Nobody checks this. That's why {problem} keeps coming back. | Nobody checks this | reframe_villain, board_explainer |
| H10 | callout_AB_one_frame | State A (left) and desired state B (right) in one frame, presenter between them pointing… | If your {object} looks like this and you want it to look like this before {deadline}... | From this → to this | callout_goal |
| H11 | audience_callout | Presenter points straight at the lens, slight lean-in, set behind tells the niche… | {audience}, this one's for you. | {audience}, this one's for you | callout_goal, who_its_for, numbered_list |
| H12 | deadline | Calendar/countdown prop or seasonal set dressing, presenter tapping it. | You have {timeframe} until {deadline}. Here's the one thing to do now. | {timeframe} left | callout_goal, who_its_for |
| H13 | catch_in_the_act | Hand enters frame and stops the wrong action mid-move (grabs the wrist / takes the tool… | Stop. You're {doing X} wrong. | STOP. | stop_doing |
| H14 | damage_reveal | Macro of the damage the mistake causes (scratched pan, frayed cable), hard cut to… | This is what {doing X} does to your {object}. | What {doing X} really does | stop_doing, reframe_villain |
| H15 | you_have_been | Presenter mimics the common wrong way exaggeratedly, then freezes and looks at the lens. | You've been {task} wrong your whole life. | You've been doing it wrong | stop_doing, old_school_shortcut |
| H16 | finger_count | Presenter raises three fingers to the lens; number badge pops in. | 3 things I'd check before buying any {category}. | 3 things to check | numbered_list |
| H17 | number_three_tease | Three items lined up on a table, presenter taps the third. | 3 {category} tricks - number 3 is the one nobody uses. | Number 3 nobody uses | numbered_list, stop_doing |
| H18 | pov_text | Hands-only satisfying action at frame 0 (click, pour, peel); POV text card mid-frame. | POV: {task} takes 10 seconds now. | POV: {task} in 10 s | pov_hands_demo, result_first |
| H19 | sound_first | Silent first 0.6 s on a macro of the action; the first sound is the product's own sound… | [sound]...wait for it. | Wait for it… | pov_hands_demo, unboxing |
| H20 | texture_macro | Extreme macro of the product texture / material stretching, foaming, pouring. | Look at this {texture word}. | This texture | pov_hands_demo |
| H21 | box_slam | Box slides into frame / lands on the table with a thud, presenter's hands on the lid. | Everything inside the {product} - and the one thing nobody mentions. | What's inside? | unboxing |
| H22 | shake_the_box | Presenter shakes the sealed box next to their ear, grinning at the lens. | {price} for this. Let's see if it's worth it. | Worth {price}? | unboxing, faq_objection |
| H23 | split_same_test | Split frame: two items, identical setup, both about to be tested. | Same price. Same {task}. Watch the difference. | Same price. Watch. | side_by_side |
| H24 | guess_which | Two unlabeled items held up, one in each hand. | One of these lasts {number} times longer. Guess which. | Guess which lasts | side_by_side, price_math |
| H25 | result_hero | Finished result in a hero shot (clean oven, organised drawer, plated dish), slow push-in. | This took {time} and one {category}. | {time} and one {category} | result_first |
| H26 | rewind | Result shot, then a 0.5 s reverse-motion rewind to the messy before state. | 20 minutes ago this looked like... this. | 20 minutes ago… | result_first |
| H27 | mid_routine | Selfie POV mid-routine (pouring coffee, applying cream), half-awake look. | My {time of day} routine in {number} steps - keep step 2. | My routine, {number} steps | routine_stack |
| H28 | steal_this | Flat-lay of the routine items, hand slides them into line one by one. | If your {time of day} feels chaotic, steal this. | Steal this routine | routine_stack, numbered_list |
| H29 | grandma_method | Grandparent persona doing the old method in a vintage kitchen/shed, warm light. | My grandmother did {task} like this. She was right. | Grandma was right | old_school_shortcut |
| H30 | before_x_existed | Old tools laid out (enamel pot, brush, bucket), presenter picks one up. | Before {category} existed, people did this. | Before {category} existed | old_school_shortcut |
| H31 | board_question | Presenter at a whiteboard/cutaway prop uncaps a marker and draws one line. | Why does {problem} happen? One drawing. | Why {problem} happens | board_explainer |
| H32 | cutaway_object | Object cut in half (cutaway prop) held to the lens. | This is the part of {object} nobody shows you. | The part nobody shows | board_explainer, visual_metaphor |
| H33 | skit_wrong_way | Two-shot: B doing it wrong, A walks into frame staring. | A: 'Why are you doing it like that?' | Why like that?! | skit_two |
| H34 | skit_doubt | Two-shot: B arms crossed, A holding the product. | B: 'That won't work.' A: 'Watch.' | "That won't work." | skit_two, faq_objection |
| H35 | faq_card | FAQ card with the doubt pops in over the presenter holding the product. | 'Is {product} worth {price}?' Honest answer. | Worth {price}? Honest answer | faq_objection |
| H36 | dont_buy_if | Presenter holds the product and pushes it slightly away from the lens. | Don't buy {product} if you {disqualifier}. | Don't buy this if… | faq_objection |
| H37 | screenshot_point | Presenter cut out in front of a real screenshot, pointing at a highlighted line. | Read this line. Then look at your {object}. | Read this line | green_screen |
| H38 | number_on_screen | Real number on a real page zooms in behind the presenter. | This number surprised me: {number}. | This number: | green_screen, price_math |
| H39 | tag_them | Presenter holds a wrapped gift / the product with a bow toward the lens. | If you know someone who {quirk}, this is their gift. | Their perfect gift | who_its_for |
| H40 | identity_match | Quick 3-shot montage of three people types using the product (hands/backs, no faces… | This is for the {audience} who {quirk}. | For the {audience} | who_its_for, routine_stack |
| H41 | pile_of_waste | Presenter behind a pile of disposables/receipts sweeping them toward the lens. | You spend {price} a year on this and never notice. | {price} a year?! | price_math |
| H42 | calculator | Presenter taps a big calculator / phone calculator held to the lens, number card pops. | Let's do the math on {category}. It's not what you think. | Let's do the math | price_math, faq_objection |
| H43 | lean_in_whisper | Presenter leans into the lens fast (face fills 60% of frame), finger to lips. | Here's what most {category} sellers never mention about {object}. | Nobody mentions this | reframe_villain, board_explainer, not_x_not_y |
| H44 | object_drop | Object drops into frame and lands with a thud on the table at frame 0. | This {object} turns {task} into a {number}-second job. | {number}-second job | pov_hands_demo, unboxing, result_first |
| H45 | mid_sentence_start | Cold open mid-sentence, mid-gesture, as if the viewer walked in. | ...and that's exactly why you should never {do X}. Let me show you. | Never {do X} | stop_doing, routine_stack, free_tip_upgrade |
| H46 | question_and_show | Presenter asks, then immediately cuts to the evidence close-up before answering. | Why does your {object} {problem}? Look. | Why? Look. | reframe_villain, spot_the_signs |
| H47 | save_this | Recipe/steps card slides in over a finished result. | Save this before you {next occasion}. | Save this | free_tip_upgrade, routine_stack, old_school_shortcut |
| H48 | challenge | Presenter sets a timer on the table and starts the task. | {task} in under {number} seconds. Watch. | Under {number} seconds | pov_hands_demo, side_by_side, result_first |
| H49 | wrong_assumption | Presenter holds the expensive-looking option, then swaps to a cheaper everyday one. | You don't need a {expensive thing}. You need this. | You don't need that | price_math, not_x_not_y |
| H50 | series_part2 | Same set and framing as the previous video, 'Part 2' card. | Part 2: what to use for {problem}. (Say 'you asked' only if real comments asked.) | Part 2 | faq_objection, free_tip_upgrade |

## 5. Shot grammar

Each beat gets one grammar shot; `type` is what the renderer sees (`talk`, `talk_action`, `hands`, `product`, `metaphor`, `broll`, `card`). Long beats are split into sub-shots at word times by the renderer.

| Shot | Type | Mouth on camera | Cost | What | Key rules |
|---|---|---|---|---|---|
| TALK | talk | yes | 1 | Presenter speaks to the lens, waist-up or chest-up, light gestures; may hold a non-product prop already in the keyframe (mug, board, tool). | Render one HeyGen clip per continuous talking stretch (2-4 sentences), then cut it at the pauses: per-clip rounding makes many tiny clips… |
| TALK_PRODUCT | talk | yes | 1 | TALK with the real product held still at chest height, label square to camera, from frame 0. | Product never enters frame fast, never switches hands, never rotates: those moments smear the label. |
| SELFIE | talk | yes | 1 | Arm-out selfie framing (one arm leaves frame toward the phone), intimate, used for result/benefit cascades and CTAs. | Cut at blinks for invisible jump cuts. |
| ACTION_TALK | talk_action | yes | 3 | Hands do a task (pour, squeeze, point across frame, slide a tray away, bring the product up) while the presenter speaks on camera. | Max ~3 s used per sentence; keep ACTION_TALK under 35% of runtime (15% on budget tier). |
| ACTION_VO | hands | no | 2 | Same presenter and set, but framed at chest level (face cropped at the nose) or with an in-clip push-in/tilt down to the hands, or… | One verb per clip, cut on the ingredient/step word. |
| HANDS_BROLL | hands | no | 2 | 0.8-2.5 s close-up of hands, ingredient, texture, application or result; voice-over continues. | Generate 4-5 s, use 0.8-2.5 s. |
| PRODUCT_HERO | product | no | 0 | The real packshot (background removed) on a set surface: slow push, parallax, light sweep, cap twist from real footage, or label close-up. | Never invent packaging text; brand and product name come from the product card. |
| METAPHOR_PROP | metaphor | no | 2 | A physical stand-in makes an invisible problem visible (clear pipe full of gunk, tangled cable ball for app chaos, leaky bucket for wasted… | The metaphor illustrates; it never shows the product doing something it cannot do. |
| TWO_SHOT | talk_action | yes | 3 | Two people: partner, friend, customer, neighbour. | No body-shaming, no fabricated 'after' of a person, no minors. |
| REACTION | broll | no | 2 | 0.5-1.2 s silent face beat: raised eyebrows, nod, wink, 'wow' mouth, used after a demo payoff or to punctuate a punchline. | Max one per 10 s. |
| SPLIT | broll | no | 1 | Two states or two items in one frame (left/right or top/bottom), or a match cut on identical composition. | Objects and spaces only. Never a before/after of a person's body, face, skin or weight. |
| GREEN_SCREEN | talk | yes | 1 | Presenter (cut out) in front of a real screenshot: product page, real review count, real article, spec sheet, the user's own data. | Only screenshots the user uploaded or a URL they gave; never generate a press page, review, comment or rating. |
| TEXT_CARD | card | no | 0 | Full-frame or half-frame card rendered locally: hook headline, number badge, recipe/ingredient list, price math, FAQ card, offer card. | Numbers come from the product card or user input only. |
| SCREEN_DEMO | product | no | 0 | Real capture of an app/website/software (Screen Record Studio) in a phone or laptop frame, optionally with the presenter as a corner bubble. | Never generate fake app UI with a video model; capture the real product. |

**Prompt rules for keyframes and motion:** vertical 9:16 smartphone photo, natural light, deep focus, true-to-life skin, no on-image text; the persona reference image keeps face, hair and wardrobe identical in every shot; the product reference keeps shape, colour, size and the exact label words, held still, label square to the camera, fingers below the label; one physical action per clip, named in the motion prompt; no new objects appear.

**By budget tier:**

- **lean:** Talk-heavy: talking head with the product in hand carries the video; action plays as voice-over with the mouth hidden; product shots are local motion. Avoid: ACTION_TALK, TWO_SHOT, METAPHOR_PROP.
- **standard:** One or two talk-while-doing beats; hands/macro inserts at 720p. Avoid: TWO_SHOT.
- **pro:** 1080p action shots and precise lip-sync on talk-while-doing beats.
- **premium:** Best-of-2 action shots; skits and metaphor payoffs at full quality.

## 6. Product integration patterns

| ID | Pattern | Where | Bridge lines | Visual |
|---|---|---|---|---|
| P_UPGRADE | Free tip -> product as the upgrade/shortcut | after the tip and a 1 s concession, at 55-70% of runtime; plant the product visibly from the tip section | This helps. But if you want it {faster/easier/every day}: / No time for {old way}? I put exactly this into one {unit}. / The free way works. This is the lazy way. | product comes up from below frame on the bridge word (first+last-frame clip), or the tip tray slides out on 'But' |
| P_INGREDIENT | Product is one step inside the demo | inside the value steps, 25-45% of runtime, then recapped | Step 2 is where {product} comes in. / Instead of {generic ingredient}, I use this. | label to the lens during the step; 1 s PRODUCT_HERO insert |
| P_DEMO | Product doing its real job | from second 3-8 onward | Watch what happens when {action}. / Here's {product} on {object}. | real footage for performance; AI only for application; foley |
| P_COMPARE | Generic vs product | throughout; verdict at 60-75% | Same test, same amount. / Here's the one difference that matters: {attribute}. | SPLIT; never a named competitor |
| P_UNBOX | Unboxing / first use | product from frame 0 (box) | Let's see what's inside. / First thing I noticed: {feature}. | real packaging and contents only |
| P_PAS | Problem -> agitate -> product | product at 35-55% | That's exactly what {product} is built for. / Here's how to fix {cause} at the source. | problem shots on objects, product hero, use inserts |
| P_PLANT | Planted early, named late | visible from 10-20%, named at 55-70% | You've probably noticed this on the table... | product on the counter/shelf in every set, label facing camera |
| P_SWAP | Replace a bad habit/tool | after the mistake(s), 50-65% | Do this instead. / Swap {old tool} for this. | old tool goes out of frame, product comes in |
| P_RESULT_FIRST | Result first, product is the key step | result at 0 s, product at 40-60% | The step that made the difference: | result hero -> rewind -> steps |
| P_GIFT | The gift / identity match | product in hand from frame 0 | If you know someone who {quirk}... | wrapped or bowed product, profile montage |
| P_ROUTINE | One step in a routine | step 2 of 3-4, recap at 75% | Step 2 - the one that does the heavy lifting: | flat-lay + in-use insert |
| P_OBJECTION | Answer to a doubt | product from frame 0 (FAQ card) | Fair question. Here's the answer. / It's not for you if {disqualifier}. | FAQ card + proof inserts |
| P_MATH | Cost per use / savings | math card at 15-40%, product at 40-60% | That's {price} a year. This pays for itself after {number} uses. | TEXT_CARD numbers from inputs only |
| P_EXPLAINER | Mechanism explained, product = applied version | product at 55-70% | That's exactly how {product} is built. | board/diagram -> product cutaway |

## 7. Caption styles

- **editorial** — Bold sans + italic serif on the key word, 1-4 words, mid-frame.
- **punch** — Heavy condensed caps, one accent-coloured word, thin dark stroke.
- **clean** — Sentence case, soft shadow, calm.
- **none** — Nothing burned in (the platform's own captions only).

- Captions are rendered from the SCRIPT text aligned with ElevenLabs /with-timestamps, never from ASR.
- Brand and product names are forced from the product card (exact spelling and casing).
- Safe zone on 1080x1920: keep text out of the top 200 px, the bottom 420 px and the right 164 px; centre box ~900x1300.
- Collision avoidance: detect face/mouth/hands/label boxes per clip and move the block up or down; never cover the label or the mouth.
- AI disclosure tag burned in for the whole video: small (28-32 px) 'AI-generated' / 'KI-generiert', top-left inside the safe zone, 70% opacity. Add 'Ad'/'Werbung'/'Anzeige' next to it when the CTA is an affiliate or shop link.
- No card shorter than 0.25 s. Caption QA: diff rendered captions against the script before export.

## 8. Persona archetypes

Characters, never credentialed professionals. Authority is SHOWN (doing, explaining, set, physique, skill), never ASSERTED (titles, years, patients, clients, degrees). Allowed 'I': what the persona is doing on camera right now ('Let me show you', 'I'll pour this in'). Not allowed: past experience, results, credentials ('it fixed my...', 'after 15 years...', 'my clients...').

| ID | Name | Age | Look · wardrobe | Setting | Fits | Never |
|---|---|---|---|---|---|---|
| silver_coach | Silver Coach | 62 | man in his early sixties, lean and athletic, silver hair, short grey beard, clear-rimmed glasses · plain dark fitted t-shirt | bright home studio with a wooden table, shelves of jars and plants, window daylight | fitness gear, kitchen & food, men's grooming, sports nutrition (authorised claims only) | '15 years working with clients'; 'my patients'; any title |
| studio_host | Studio Host | 38 | woman in her late thirties, shoulder-length blonde hair, natural make-up, small gold hoop earrings · cream linen shirt or soft knit (never a clinical tunic) | bright white studio kitchen with open shelves and plants | beauty (cosmetic), home & kitchen, cleaning, food & drink | clinical tunic/scrubs/white coat for health products; certificates on the wall; '15 years working with women' |
| specialist | The Specialist (expert-coded, no titles) | 50 | man around fifty, neat short beard, short greying hair · work apron over a smart-casual shirt with rolled sleeves | tidy workshop bench with a pegboard of tools and a whiteboard | tech & appliances, tools, software/B2B, home improvement | degree/title claims; 'as an engineer/doctor/advisor'; investment advice or return promises |
| grandma | Grandma | 72 | woman in her early seventies, silver hair in a bun, warm smile lines, reading glasses on a chain · cardigan and floral apron | vintage kitchen with enamel pots, wooden table, lace curtain, warm window light | food & baking, cleaning & laundry, garden, kitchen gadgets | folk-medicine health claims; 'my doctor said' |
| grandpa_tinkerer | Grandpa Tinkerer | 74 | man in his mid seventies, weathered hands, white stubble · flannel shirt, braces, flat cap | garden shed workshop with old tools on a pegboard | tools, garden, DIY, outdoor & fishing | professional licence claims |
| shift_worker | Shift Worker | 32 | woman in her early thirties, hair tied back, tired-but-warm face · plain work polo shirt or uniform top without any logo or text (no scrubs) | staff break room or a car after a late shift | comfortable shoes (product-card comfort facts only), lunch boxes & thermoses, sleep masks & earplugs (non-medical), planners | 'as a nurse'; any health, medical or beauty product; implying medical expertise |
| mechanic | Garage Mechanic | 45 | man in his mid forties, short hair, a little grease on the hands · grey work shirt with rolled sleeves, cap | garage with an open bonnet, tool chest, daylight from the door | car care, tools, workwear, hand cleaner | certification claims; unbranded-car fakes of real models' badges |
| home_cook | Home Cook | 38 | woman in her late thirties, hair tied up, friendly face · linen apron over a t-shirt, rolled sleeves | bright home kitchen with a wooden board and a gas hob | cookware & knives, spices & food, kitchen gadgets, meal kits | 'chef with 20 years in restaurants' |
| busy_mom | Busy Parent | 34 | woman in her mid thirties, messy bun, no heavy make-up · casual knit sweater | family kitchen with a few toys in the background (no children on screen) | household & cleaning, laundry, meal prep, organisation | minors on screen; child health claims |
| student | Student (adult, 20+) | 22 | clearly adult man in his early twenties, tousled hair · hoodie, headphones around the neck | small shared flat with a desk and fairy lights | budget food, tech accessories, study apps, desk gear | looking under 18; alcohol/energy-drink overuse framing |
| diy_dad | DIY Dad | 42 | man in his early forties, short beard · plain t-shirt or flannel, cap | backyard workbench or garage | grill & outdoor, garden, tools, home repair | trade licence claims |
| skincare_friend | Skincare Friend | 28 | woman in her late twenties, dewy skin, minimal make-up · headband and soft bathrobe | bathroom vanity with soft ring-light glow, unbranded bottles on a shelf | cosmetics (cosmetic claims only), haircare, beauty tools, fragrance | dermatologist/esthetician titles; treating acne/eczema/disease; before/after of skin |
| tech_reviewer | Tech Reviewer | 30 | man around thirty, short hair, glasses · plain t-shirt | desk setup with soft LED backlight and tidy cables | gadgets, accessories, software/apps, gaming gear | fake benchmark numbers; fake app UI |
| gardener | Garden Neighbour | 55 | woman in her mid fifties, sun-kissed skin, grey-blonde hair · sun hat, linen shirt, gardening gloves | vegetable garden or greenhouse in morning light | plants & seeds, garden tools, lawn care, bird feeders | pesticide efficacy beyond label claims |
| pet_parent | Pet Parent | 33 | woman in her early thirties, relaxed ponytail · casual sweater with a few pet hairs | cosy living room with a friendly dog or cat | pet food & treats, grooming, toys, pet-hair cleaning | vet titles; pet health/disease claims |
| money_savvy | Money-Savvy Friend | 35 | man in his mid thirties, tidy hair, friendly · cardigan over a t-shirt | kitchen table with a notebook, receipts and a jar of coins | refills & reusables, subscriptions, budgeting apps, energy savers | investment/credit advice; guaranteed savings; fake 'was' prices |
| trail_buddy | Trail Buddy | 30 | woman around thirty, windswept hair, outdoorsy · outdoor jacket, beanie, backpack straps | trailhead or campsite in daylight | outdoor gear, travel accessories, bottles & thermoses, power banks | safety-certification claims not on the product card |
| shop_owner | Shop Owner | 42 | man in his early forties, warm and practical · apron over a smart-casual shirt (name tag without text) | small shop or café counter | B2B tools, POS & software, packaging, small-business services | revenue/result promises; fake customer quotes |
| gym_friend | Gym Friend | 28 | athletic woman in her late twenties, ponytail · sports top with a light overshirt | bright home gym | activewear, equipment, shakers & bottles, sports nutrition (authorised claims) | body transformation claims; weight-loss rates |
| remote_worker | Remote Worker | 32 | man in his early thirties, relaxed, short beard · knit sweater, headphones | home office corner with plants and a window | ergonomics, desk accessories, productivity apps, headphones | medical ergonomics claims (back pain cures) |

## 9. CTAs

| Kind | English | German | Czech | Spanish | French | Polish |
|---|---|---|---|---|---|---|
| bio | The link to {product} is in my bio. | Den Link zu {product} findest du in meiner Bio. | Odkaz na {product} najdeš v mém profilu. | El enlace a {product} está en mi perfil. | Le lien vers {product} est dans ma bio. | Link do {product} znajdziesz w moim profilu. |
| shop | Tap the orange cart below to get {product}. | Tipp unten auf den orangen Warenkorb. | Klikni dole na oranžový košík. | Toca el carrito naranja de abajo. | Appuie sur le panier orange en bas. | Kliknij pomarańczowy koszyk na dole. |
| comment | Comment {keyword} and I'll send you the link. | Kommentier {keyword} und ich schick dir den Link. | Napiš do komentáře {keyword} a pošlu ti odkaz. | Comenta {keyword} y te mando el enlace. | Commente {keyword} et je t'envoie le lien. | Napisz w komentarzu {keyword}, a wyślę ci link. |
| url | You'll find it at {url_spoken}. | Du findest es auf {url_spoken}. | Najdeš to na {url_spoken}. | Lo encuentras en {url_spoken}. | Tu le trouves sur {url_spoken}. | Znajdziesz to na {url_spoken}. |
| follow | Follow for the next one. | Folg mir für den nächsten Tipp. | Sleduj mě, ať ti neuteče další tip. | Sígueme para el siguiente. | Abonne-toi pour la suite. | Obserwuj, żeby nie przegapić kolejnego. |

- **CTA_SHOP_CART** "Tap the orange cart below." — TikTok Shop product linked to the video; put the Shop link on as many videos as possible
- **CTA_LINK_BIO** "The link to {product} is in my bio." — organic Reels/TikTok/Shorts, Amazon/affiliate; add 'Ad/Werbung' tag
- **CTA_COMMENT_KEYWORD** "Comment {keyword} and I'll send you {deliverable}." — a ManyChat-style DM flow exists and delivers something real (link, card, discount)
- **CTA_SAVE** "Save this for {occasion}." — recipes, routines, checklists - saves are a strong ranking signal
- **CTA_FOLLOW_SERIES** "Follow so you don't miss part 2." — organic only; drop from paid cuts
- **CTA_TAG** "Tag someone who {quirk}." — gifts, skits, identity formats
- **CTA_OFFER_REAL** "{offer} until {real date}." — only with a real, documented offer or shipping cut-off; never fake scarcity

Disclosure line under every post: ad label (when the video sells) + AI label — English: "#ad · AI-generated", German: "Werbung · KI-generiert", Czech: "Reklama · Generováno AI", Spanish: "Publicidad · Generado con IA", French: "Publicité · Généré par IA", Polish: "Reklama · Wygenerowane przez AI".

## 10. Guard-rails (the claims linter enforces these)

The linter runs on every script before the voice is recorded: keyword lists per language (`claims_rules.json`: disease/cure/detox words, time-bound results, weight-loss amounts, hormone and body-mechanism claims, credentials, first-person results by the AI persona, absolute claims, fake reviews/press, unsupported numbers) plus a Claude pass that rewrites flagged lines into compliant ones with the same energy. For EU food and supplements it offers the authorised claim wording (Reg. 432/2012) for the nutrients on the product card. Nothing is blocked silently: every flag is shown in the Scripts step.

| ID | Rule | Applies to | Action |
|---|---|---|---|
| G01 | No disease, cure, treatment or diagnosis claims; no 'detox/cleanse/flush toxins', 'poisoned organ', 'dissolves buildup in your gut/liver'. | all | block + rewrite to experience/habit language |
| G02 | Food/supplements in the EU: only authorised health claims (Reg. 432/2012) for the specific nutrient, in the authorised wording; no hormone/cortisol/testosterone/fat-burning mechanisms; no 'health harmed if you don't take it'. | food, drinks, supplements | replace with authorised claim from the product card's nutrient list; else drop |
| G03 | No rate/amount of weight loss and no time-bound body/health results ('in 3 days', 'before the year ends', 'belly gets flatter'). | all health, beauty, food, fitness | block |
| G04 | No credentials or professional identity for AI personas: no 'Dr.', doctor, nurse, pharmacist, nutritionist, therapist, dermatologist, 'X years of experience', 'my patients/clients'. No white coats, scrubs, stethoscopes, clinic certificates or pharmacy counters for health/beauty products. TikTok Shop bans AI 'experts' for health products. | all (props: health/beauty) | block |
| G05 | No fabricated testimonials: the AI persona never reports personal results or past experience with the product; no fake customers, reviews, comments, ratings, vox pops or press pages. | all | block; rewrite to demonstration/feature language |
| G06 | Disclose AI: burn in 'AI-generated'/'KI-generiert' for the whole video and tell the user to switch on the platform AI label (TikTok AIGC toggle, Meta AI info, YouTube altered content). EU AI Act Art. 50 (from 2026-08-02), NY GBL 396-b. Keep C2PA/SynthID metadata where possible. | all | auto |
| G07 | No before/after of people (body, face, skin, hair, weight), real or generated. Before/after of objects/spaces only; if it shows product performance it must be real footage from the user; never compress time to imply instant results. | all | block (people) / require real footage (performance) |
| G08 | No body-shaming, headless 'belly props', fear/disgust organ visuals or damaged-organ imagery; metaphor props stay mild and are tagged 'Illustration'. | all; strict in paid ads | block / tone down |
| G09 | No third-party trademarks, logos, packaging or brand names as props or strawmen. Use generic unbranded items. | all | block; replace with generic prop |
| G10 | Product truth: same size, colour, quantity, label and features as the packshot; never animate a static product doing something it cannot do; label OCR must match the product card. | all | QA gate, re-roll |
| G11 | Comparative claims only against 'generic/typical' alternatives and only on verifiable attributes; performance comparisons need real test footage. | all | warn / require evidence |
| G12 | Ad disclosure: 'Ad'/'Werbung'/'Anzeige'/'#ad' when the CTA is an affiliate, Amazon or Shop link (UWG 5a, FTC). | all monetised | auto |
| G13 | No fake scarcity, fake countdowns, invented discounts or 'was' prices; prices and offers only from the product card. | all | block |
| G14 | Fact-check every free tip for safety and truth before voice: no unsafe dosing (e.g. daily high doses of kitchen staples), no medical DIY, no hazardous chemical mixing. | all tips | block + replace tip |
| G15 | No minors on screen and no personas that look under 20; do not target children. | all | block |
| G16 | No real-person look-alikes, celebrity voices or voice clones without a consent record. | all | block |
| G17 | No anti-authority health tropes ('what no doctor tells you', 'doctors hate this'). | health, food, supplements | block |
| G18 | Regulated categories (finance, alcohol, gambling, weight-loss, medical devices, CBD) get a warning and the stricter platform policy; no guaranteed returns or income claims. | regulated | warn + restrict formats |
| G19 | Comment-bait ('Comment YES') only with a real deliverable behind the keyword; drop from paid ads. | all | rewrite |
| G20 | Absolute claims ('the best', 'guaranteed', '100%', 'instantly') only if substantiated on the product card. | all | rewrite |

## 11. Sound and edit

- **Voice:** one take for the whole script, /with-timestamps; stitch paragraphs with previous_text/next_text; speed 1.0-1.12 (persona), stability 0.35-0.5, similarity 0.75-0.85; audio tags [excited] [laughs softly] [whispers]; ellipses for pauses; CAPS for one stressed word; numbers spelled out; brand in IPA slashes.
- **Music:** soft ambient pad / lo-fi piano / acoustic, continuous across cuts, 18-25 dB under the voice.
- **Foley:** diegetic action sounds on every hands action: pour, splash, clink, fizz, squeeze, cap twist, box tape, click (~-20 dB relative to voice peaks; clearly audible).
- **Accents:** max 2 per video: a soft whoosh/riser into the pivot ('But...'), a tick/pop on the product reveal; nothing on ordinary cuts.
- **Master:** -14 LUFS integrated, true peak <= -1 dBTP, LRA 2-4 LU; voice mono-centred, music stereo. **Start/end:** first word at frame 0-3 (no lead-in); end 0.1-0.35 s after the last word; no end card; no black tail.
- Hard cuts only, placed in speech pauses (0.25-0.45 s) or on a word onset. ASL 2.4-3.2 s.
- Talking clips max 4-5 s (CTA up to 6 s); split longer HeyGen renders at the pauses.
- Consecutive clips from the same keyframe = natural creator jump cuts; but change scale (MCU / medium / chest-level / ECU / macro) at least every 3 shots.
- First frame = mid-action, eyes open, proof object fully visible, caption already on; it doubles as the thumbnail.
- Gestures land on keywords (glass up on 'morning', tray out on 'But', product in on the bridge word): name the word in the motion prompt.
- Plan a retention 'kick' at 40-60% of runtime (scale change, macro insert, reveal) - long 7-8 s holds sag there.
- Insert a HANDS_BROLL macro over every continuity jump (liquid colour, prop teleports).
- Loop ending: last line/frame rhymes with frame 0.
- Exports per job: master (30-60 s), ad cut 20-30 s (hook + one proof + product + CTA, no follow CTA), teaser 9-15 s (hook only + product card). All from the same assets.
- Speed changes on talking clips <= 1.1x; conform HeyGen 25 fps and 24 fps i2v to the 30 fps timeline.

## 12. QA gates

| Gate | Stage | Check |
|---|---|---|
| Q_CLAIMS | script, before TTS | claims linter (G01-G20) via LLM + keyword lists; per-market allowed-claims list |
| Q_FACTS | script, before TTS | free tip fact-check for safety/truth (G14) |
| Q_FACE | keyframes + sampled video frames | face-ID similarity vs persona sheet (faceid.py), reject below floor |
| Q_LABEL | keyframes + every 0.5 s of product clips | OCR fuzzy match of brand + product name vs product card |
| Q_HANDS | keyframes + clips | vision LLM: finger count, object integrity, props appearing/vanishing |
| Q_CONTINUITY | sequence | vision LLM: prop state progression (liquid colour/level, items inside), wardrobe/accessory drift (watch, mic) |
| Q_LIPSYNC | talking clips | mouth closed in pauses, AV offset < 80 ms |
| Q_FLICKER | clips | luma jump detector |
| Q_CAPTIONS | render | caption text == script text; brand spelling; no mid-word breaks; safe zone; no overlap with label/mouth |
| Q_AUDIO | master | -14 LUFS +-1, TP <= -1 dBTP, no black/silent tail |

## 13. One product, many videos (library v11)

Learned from 95 reference reels (three accounts, two languages). `library.json` holds the machine-readable data: `tracks`, `angles`, `vehicles`, `motion_patterns`, `series_templates`, `ai_tells`, `director`, `plan_30`.

### 13.1 Two tracks

| Track | What it is | CTA | Length |
|---|---|---|---|
| **reach** | Pure value (recipe, test, ritual, myth, fix). No pitch: the product is never named or sold, and it may appear silently in one shot at most. | Comment a keyword for the full steps (a real deliverable by DM) + follow, or save | 30-45 s |
| **sell** | The same kind of value first, then the product as the easier upgrade, after the full free payload (55-70 % of the runtime). The pitch is 25 s or less. | The batch's CTA | the batch's length |

- **Why two tracks:** reach reels earned 1.4x, 4x and 12x the median plays of the same accounts' sell reels, with about 3x the likes per play.
- **Lengths:** 25-45 s is the sweet spot; 70-100 s was the dead zone in every account.
- **Mix:** `settings.mix` is `auto` (2 reach : 1 sell from 3 videos up, in an R-R-S rhythm; 1-2 videos are sell only), `reach`, `sell`, or a ratio such as `1:1`.

### 13.2 What the winners share
1. Frame 0 shows hands doing something to a material that reacts (a pour, a powder stream, a crumb break, foam), with the caption already on.
2. Speech starts at 0.0 s with a hook line of 8 words or fewer.
3. The payoff lands within 6 s.
4. One saveable idea with exact quantities, one ingredient or step per 1-1.5 s.
5. It serves the audience's core need, not a side niche.
6. **The opening decides reach.** The same body earned 8.6k to 1.16M plays under ten different openings. So a new video needs a new opening image (hook object + action + setting), not a new wording.

### 13.3 The content cube
Every video is one cell of **angle × vehicle × format**, plus its own opening.
- **Angles:** use, ritual, truth, source, mistake, swap, signal, moment, who, story, proof, objection.
- **Vehicles:** recipe, ritual, test, myth, ingredient, season, occasion, audience, place, tool, mistake, challenge.

**Engine rules:**
- **R1:** a new account runs 2 reach : 1 sell.
- **R2:** sell videos reuse a vehicle item that won as reach.
- **R3:** every sell video carries a full free payload.
- **R4:** openings rotate on four axes: hook object, action verb, setting and opening line family.
- **R5:** a sell body may serve up to 6 openings before it is rewritten.
- **R6:** never more than 2 CTAs, and never fake scarcity.

### 13.4 New formats
Every new format has beat plans for 20/30/45/60 s, and each beat names its motion patterns (`patterns`).
- **Formats that can be reach or sell:** for a reach video, the writer drops the product beats.
- **Reach-first formats used for a sell video:** if the plan has no product beat, one is added before the CTA.

#### `mix_reveal` — Mix Reveal (did you know if you mix...)
- **What it is:** a selfie-POV cook-along. Bowl at chest height, one ingredient per second, then the result held to the lens and broken open.
- **Then:** two or three ingredients held whole to the lens, one true fact each, and a walk-out CTA.
- **Track and hooks:** reach star, with a sell variant at 60 s. Hooks H51, H58, H59, H62, H75, H82.

#### `cook_along_upgrade` — Cook-Along -> Upgrade
- **What it is:** a fail demo (common fixes poured into a clear vessel, nothing changes), then the recipe at the station.
- **Then:** the bridge, and the product among its real raw ingredients on a crate or board, with 2 card facts.
- **Track and hooks:** the default sell body. Hooks H53, H54, H63, H87, H90.

#### `truth_test` — Kitchen Truth Test
- **What it is:** 3-5 honest home tests in clear water (sink, float, dissolve, colour bleed), with two glasses side by side.
- **Rules:** only verified, true tests, and no brands.
- **Track and hooks:** reach. The sell variant only works with real footage the user films. Hooks H55, H56, H57, H76, H77.

#### `see_through_demo` — See-Through Demo (three fails, one pass)
- **What it is:** three common fixes fail in a clear vessel, then the right method visibly works.
- **Rules:** objects only, and the pass must match a real property of the product.

#### `put_x_on_y` — Put X on Y and Watch
- **What it is:** a powder or liquid goes onto food or an object at the lens, then into the blender or pan, then the result is held to the lens outside.
- **Rule:** the target is never a body.

#### `skit_cold_open` — Skit Cold Open -> Value
- **What it is:** a conflict line at 0.0 s, singles every 1-3 s, and a diegetic bridge (phone or recipe card held up).
- **Then:** the presenter does the value, the product sits inside it, and the payoff tag rides on the CTA.
- **Rules:** the conflict is about habits, taste, money, food or objects only. It needs a second character.

#### `day_n` — Day 1 -> Day N (series)
- **What it is:** the same locked framing on Day 1 and on Day N, and only the object changes (a ferment, sprouts, a pantry, a pack running down).
- **Rules:** never a body. The day label is on-screen text, never drawn.

#### `ingredient_spotlight` — Ingredient Spotlight
- **What it is:** one ingredient or component from the product card, held to the lens, cut open, with three true facts and one fast use.
- **Track:** reach, or sell ("it's also in this").

#### `one_base_three_ways` — One Base, Three Ways
- **What it is:** three finished results lined up, then the base, then way one, two and three.
- **Sell:** the product is the base or one step of every way.

#### `swap_board` — Swap Board (three swaps)
- **What it is:** the wrong item tossed in the bin, then three swaps with the old item in one hand and the new one in the other, one fact each.
- **Sell:** swap three is the product, compared against a generic only.

#### `ritual_clock` — Ritual Clock (time-stamped routine)
- **What it is:** a routine whose clock times are on-screen text, never drawn. The product is one real step in the middle, not the end.

**Updated v1 formats:**
- `spot_the_signs`: the signs are objects and habits, tapped with a wooden pointer.
- `stop_doing`: every "stop" line gets a physical demo of the old habit failing.
- `free_tip_upgrade`: stays for 20 s ad cuts, and `cook_along_upgrade` is the new sell body.

### 13.5 Hooks H51-H97
Every hook has motion in frame 0 and speech at 0.0 s, reads muted within 1 s, and pays off within 6 s. None uses an anti-authority trope, a body target or a time-bound result. The writer adapts the slots to the product.

Rotate one line family per opening, and never the same family twice in a row: did-you-know, put-X-on-Y, stop-doing, rule-of-three, truth-test, which-one, equation, throw-away, day-label, conflict-line, callout-object, read-the-back, one-spoon, time-rule, moment, mistake.

| id | family | verbal |
|---|---|---|
| H51 | did_you_know | Did you know if you mix {A}, {B} and {C}... |
| H52 | put_x_on_y | Put {X} on {Y} and just watch. |
| H53 | stop_doing | Stop {habit}. It's not enough on its own. |
| H54 | rule_of_three | This is {sign}. This is {sign}. And this one too. |
| H55 | truth_test | If you bought {item} at the store, drop a spoonful in water. |
| H56 | which_one | Same {item}. Watch which one {reacts}. |
| H57 | read_the_back | The front says {claim}. The back says this. |
| H58 | equation | {N} ingredients plus {time} equals this. |
| H59 | equation | No {thing}. No {thing}. Just this inside. |
| H60 | did_you_know | I make a box of these every {day} and it's gone by {day}. |
| H61 | equation | {N} ingredients, zero {thing}, and it tastes like {treat}. |
| H62 | equation | Bakery {food}. No {thing}. |
| H63 | which_one | {A} or {B}? Only one does {property}. Watch. |
| H64 | throw_away | Most people throw this part away. |
| H65 | day_label | Day one. Same jar, same spot, every day. |
| H66 | equation | This took {N} seconds of work. The {appliance} did the rest. |
| H67 | mistake | You've been storing {item} wrong. |
| H68 | time_rule | The {N}-minute rule I follow before {task}. |
| H69 | mistake | If your {object} does this, do this. |
| H70 | moment | The {season} version of {classic}. |
| H71 | conflict_line | My {partner} asked why I {quirk}. This is why. |
| H72 | conflict_line | You put WHAT in your {drink}? |
| H73 | conflict_line | Don't tell them this has no {thing}. |
| H74 | conflict_line | I can hear you. And yes, it's {N} ingredients. |
| H75 | equation | Three things I always have, and the {N}-minute thing I make with them. |
| H76 | read_the_back | Do this {N}-second check before you buy any {category}. |
| H77 | read_the_back | Read the back, not the front. |
| H78 | moment | My grandmother did {task} like this. Here's the {N}-minute version. |
| H80 | equation | If you only cook one thing this week, make it this. |
| H81 | which_one | I tried {N} ways to {task}. Only one worked. |
| H82 | equation | {A} plus {B}. That's the whole recipe. |
| H83 | truth_test | This is what {amount} of {thing} in one {food} looks like. |
| H84 | moment | Before you {occasion}, make this. |
| H85 | moment | Freeze this now. Thank me in {month}. |
| H86 | callout_object | Everyone asks what's in this jar. |
| H87 | mistake | Wrong. Wrong. Right. |
| H88 | which_one | The cheap version and this one. Here's the real difference. |
| H89 | time_rule | Do this the night before you need it. |
| H90 | stop_doing | Not this. Not this. Definitely not this. |
| H91 | one_spoon | One spoon of this changes the whole {dish}. |
| H92 | time_rule | Is it worth {N} minutes? Let's time it. |
| H93 | callout_object | Your {appliance} can do this. |
| H94 | callout_object | Don't scroll if you own one of these. |
| H95 | day_label | Same {food}, {N} days in the fridge. Mine's on the right. |
| H96 | one_spoon | One... two... that's it. That's all it takes. |
| H97 | callout_object | Cut one open and you'll see why. |

H79 is skipped because it duplicated H19.

New placeholders: `{A}` `{B}` `{C}` `{X}` `{Y}` `{N}` `{item}` `{food}` `{thing}` `{treat}` `{time}` `{day}` `{month}` `{season}` `{classic}` `{occasion}` `{ingredient}` `{appliance}` `{dish}` `{drink}` `{habit}` `{sign}` `{claim}` `{property}` `{reacts}` `{amount}` `{partner}`.

### 13.6 Realistic motion
- **Talk patterns (T):**
  - T01 SELFIE_POV_COOK, T02 TALK_AND_DO (the eye-dip: look down on the verb, back to the lens on the next clause), T03 HOLD_TO_LENS
  - T04 INGREDIENT_TO_LENS, T05 BREAK_OPEN, T06 POUR_WHILE_TALK, T07 STIR_WHILE_TALK, T08 SIP_AND_REACT
  - T09 PRODUCT_IN_ON_BRIDGE, T10 CRATE_PRESENT, T11 POINTER_TAP, T12 WALK_OUT_CTA, T13 CROUCH_BESIDE
  - T14 COUNT_ON_FINGERS, T15 PHONE_BRIDGE, T16 SHOT_REVERSE, T17 REACTION, T18 BIN_TOSS
- **B-roll patterns (B):**
  - Liquids and powders: B01 POUR_THREAD, B02 GLUG, B03 SQUEEZE, B04 HONEY_RIBBON, B05 POWDER_STREAM, B06 PINCH, B07 FIZZ, B08 BLOOM_DISSOLVE
  - Tests and stirring: B09 SINK_FLOAT, B10 TWO_GLASS_TEST, B11 STIR_VORTEX, B12 BLENDER_VORTEX
  - Cooking: B13 DROP_SPLASH, B14 STEAM, B15 SIMMER_LID, B16 MASH, B17 WHISK_MIX, B18 BATTER_POUR, B19 ROLL_BALLS, B20 OVEN_REVEAL, B21 FRIDGE_PLACE, B22 CRUMB_BREAK
  - Prep: B23 KNIFE_SLICE, B24 GRATE, B25 CRACK_EGG, B26 SPREAD, B27 JAR_FILL, B28 JAR_SEAL, B29 STRAIN
  - Set and source: B30 LINEUP, B31 PRODUCT_USE, B32 CONDENSATION, B33 TIMELAPSE_JAR, B34 GARDEN_PICK, B35 GROCERY_PICK
- **How to write a motion prompt:**
  - Write one continuous action with a clear end state, opened by "Continuing exactly from the first frame".
  - Say "natural, unhurried real-time speed, not slow motion".
  - When hands are in frame, say "exactly two hands, five fingers each, no extra hands".
  - Use physics words for liquid weight and steam.
  - When the food is hot, draw the steam into the keyframe.
- **What to avoid:**
  - Never ask for exact counts: keep few, large pieces in frame.
  - Never use readable text in a generated set.
  - Pre-place every prop in the keyframe.
- **Split rule (lean and standard):**
  - **When it applies:** a speaking beat moves an object or a liquid.
  - **What happens:** the presenter says the line with the prop held still, and a silent hands insert shows the action.
  - **In the hook:** the hands come first, so frame 0 is the action.
  - **Pro and premium:** keep the action under the face (Kling i2v + lip-sync).
- **Captions:** editorial stays the default for every format. The references' small inline caption is the same family (white sans + an italic-serif accent word), so it is not a separate style.

### 13.7 Creative director (no repeats for one product)
1. **Candidates.** One Claude call writes 3 candidates per video, each from a different format × angle × vehicle cell. Each candidate has its own opening: hook object, action, setting and props.
2. **Judge.** One Claude call scores every candidate 0-5 on three axes and picks one per video:
   - **Originality:** new against the other candidates and against the product's earlier videos.
   - **Hook:** hands-on action at frame 0, speech from 0.0 s, payoff within 6 s.
   - **Fit:** the product's core use, feasible to film, compliant.
3. **Pick.** Each candidate gets a score:

   score = 0.30 hook + 0.30 fit + 0.15 originality + 0.25 novelty + 0.15 if the judge picked it

   The writer picks per slot the candidate with the best score minus 0.6 × its similarity to the videos already picked. Hard bans come first.
4. **Fingerprint.** Each picked concept is stored as one line in `~/.frontier/shorts/fingerprints/<product_key>.jsonl` (format, track, angle, vehicle item, hook object, action, opening words, setting, props). Planning a batch again replaces that batch's lines.

**Similarity** is a weighted overlap:

| Field | Weight |
|---|---|
| vehicle item | .20 |
| hook object | .15 |
| format | .12 |
| hook action | .10 |
| opening words | .10 |
| setting | .08 |
| angle | .07 |
| props | .06 |
| line family | .05 |
| CTA keyword | .03 |
| time of day | .02 |
| location change | .02 |

**Bans within a batch:** no two videos share any of these:
- a vehicle item
- format + hook object
- setting + action + line family
- opening words

A format also appears at most 2 times when there are 6 videos or fewer, or in 30 % of the videos above that.

**Bans against earlier batches of the same product:**
- the same vehicle item + format for 30 days
- the same hook object within the next 12 videos
- the same opening words for 60 days

**Series and AI tells:**
- **Series templates:** Mix Monday, Truth Test, Day N, Ingredient of the week, Month edition, Fix it, One base three ways, Kitchen drama, Winner spin-offs.
- **AI tells to design around:** garbled text, a wrong product in an insert, identity drift, props teleporting, liquid levels that do not rise, a third hand, the room changing between cuts, and the rubber-arm HeyGen start.
