# Frontier — using less of your Claude plan

Frontier asks Claude a lot of small questions while it makes a video: which footage fits a sentence, whether a clip
shows what the narration says, how the edit should be directed, whether a fact is true. On a Claude plan (Pro, Max)
all of that comes out of your 5-hour and weekly limits. This release makes those questions cheaper **without making
the video worse**, and shows you what each video used.

The rule we followed:

- **Changes that cannot alter what you see are on by default.** Same question, same model, same answer — only the
  waste is gone (thinking switched off where it was never used on the API route, caches that were paid for and never
  read, the same prompt sent twice, a picture fetched through a slow tool loop).
- **Anything a viewer could notice is off by default** and sits behind a `FRONTIER_TOKEN_AB_…` switch. It stays off
  until it has passed an A/B on real titles (recipes at the end of this file). None of them is offered in the Studio.
- **Your script is never touched.** Script, outline and "grow" keep their model, thinking and context exactly as
  before. Only their usage is counted.
- **One switch undoes everything:** `FRONTIER_TOKEN_DIET=0` in `.env` (then restart Frontier) and every Claude call is
  made exactly as before this release.

---

## What you will see

**On every video** (All Projects → the video → *Claude*; a "Claude ≈ $…" figure on its card)
- Tokens and calls per step: footage picks, footage check, director, fact-check, photo effects, and so on, biggest
  first, with what was read, what was written (thinking included) and how many calls went through the paid API.
- What the token saver or the budget left out, and how many answers were reused from earlier runs.
- The "≈ $" is **what the same work would cost at API list prices**. On a Claude plan you pay nothing per token; the
  figure is only a way to compare steps and videos with each other.

The same numbers are in the video's folder: `claude_report.json` (the totals, per step) and `claude_usage.jsonl` (one
line per call: step, model, tokens, seconds — **never your prompt or Claude's answer**).

**While Claude says "limit reached"** (In Progress, the Home list and the browser tab)
- *Waiting for your Claude limit to reset at 15:45.* Frontier waits for the reset and goes on by itself; nothing
  looks stuck and nothing is sent to the paid API (see *When your plan's limit is hit*).

**In Models & Keys**
- **Claude tokens** group: the token saver (Auto / On / Off), the budget per video, reuse of Claude's answers, your
  plan (only when Frontier cannot read it), the master switch, and a line saying what a render started now would use.
- A warning under the Claude model fields when Opus, a 5.5 model or Fable is picked (see *Choosing models*).
- **When it fails** gained *Anthropic API — also when your plan's limit is hit* (`pay_on_limit`).

---

## How much does a video use? (what we know, and what we don't)

Anthropic does not publish how many tokens a plan's limit holds, and does not say how a plan weighs cache writes,
cache reads, thinking or Haiku. So **we do not give you "a video takes N % of your window"**. Every such figure would
be a guess (our own estimates carried an uncertainty of about a factor of three) and a guess is not something to plan
your week around.

What you can rely on is your own video's report. To see what a video costs *your* plan: open Claude Code's `/usage`
before and after one video, while nothing else is using Claude, and put it next to the video's report.

What we measured on a real Claude Code (version 2.1.282), once:
- Every `claude -p` call carries about 770 tokens of overhead before your prompt.
- A 5,800-token footage-pick prompt wrote its whole text into Claude Code's 1-hour cache and never read it again
  (cost $0.024 at API prices). With the cache off and thinking off it cost $0.012, and it picked the same three clips.

Everything else in this file (which levers save how much) is an estimate from the code and from tests with a stand-in
for the `claude` program; none of it has been timed on a full real video yet. The report is how it gets measured.

Not yet measured, so assumed (each has a safe fallback if it turns out otherwise):
- that Claude Code caches a `--system-prompt` across separate calls;
- the exact way `CLAUDE_CODE_MAX_OUTPUT_TOKENS` cuts a reply (a cut reply is asked again without the cap);
- how many image tokens a footage-check sheet costs when it is sent inside the message instead of through Claude
  Code's Read tool (compare `claude_usage.jsonl` before and after with `FRONTIER_TOKEN_INLINE_VISION=0`);
- Pro's exact plan string (Frontier recognises any `…_pro` tier; an unknown plan gets no saver and no budget — it is
  never guessed).

---

## What changed (all on by default; none of it changes what you see)

**Counting**
- Every Claude call is metered by step (`FRONTIER_TOKEN_METER`). Claude Code is asked for JSON output so the tokens
  can be read. If a reply is an error with exit code 0, it is now treated as the failure it is, not as an answer.

**Fewer wasted tokens per call**
- **Thinking is switched off on `claude-sonnet-5`** (the default Utility / Outline / Script models) for the steps
  that choose, check and classify (`FRONTIER_TOKEN_THINKING`). The paid-API route has always run without thinking, so
  this makes the Claude Code route behave like the route Frontier was tuned on. The model, the prompt and the output
  format are unchanged. Script writing is exempt. On 5.5 models and Opus thinking cannot be switched off this way —
  hence the warning in Models & Keys.
- **Cache setting per call** (`FRONTIER_TOKEN_CACHE_TTL`): a one-off prompt is no longer written into the 1-hour cache
  (it was paid for and never read); a prompt whose start repeats keeps a 5-minute cache.
- **A reply cap** of 1.5 times what the step asks for (`FRONTIER_TOKEN_MAX_OUT`), only while thinking is off; a reply
  that the cap cut is asked again without it.
- **Haiku 5.5 for a few small jobs only**: picking a footage focus, choosing a variant, and writing the description
  and tags (`FRONTIER_TOKEN_HAIKU`, needs Claude Code 2.1.293 or newer; an older one keeps the model you chose). Checks
  that protect the picture (namesakes, burned-in text, wrong person, headline pages) stay on Sonnet unless you run their
  A/B.

The per-step settings apply to the steps that choose, check and classify: footage picks (including the wide pass and
the top-up), the search plan, namesakes, the footage check, the director, photo effects, headlines, soundbites, name
labels, the same-person check, descriptions, variants, characters, thumbnails, picture prompts, B-roll, punch-ins,
motion graphics, the mind map and the script's own word and marker checks. **Left exactly as before, only counted:**
the script, outline and "grow", the AI Style design, style kits, documentary graphics, 3D, FOLIO, TERRA, MERIDIAN,
style learning, the timeline editor's chat, short-form, product pages, and any call that does not name its step.

**Fewer questions**
- **Rules and film catalogue in a cached system prompt** (`FRONTIER_TOKEN_SYSTEM`, `…_FOOTAGE_SYSTEM`,
  `…_FOOTAGE_CATALOG`, `…_DIRECTOR_SYSTEM`): what stays the same for the whole video is sent once, byte for byte,
  and read from the cache afterwards. The wide and top-up passes see the same candidate shots as before — the catalogue
  is the union of every call's own shots and each call still names its own ids. Used only where the route caches a
  system prompt (Claude Code, Anthropic API, OpenLux), never on a render-farm pod or kie. This moves text from the
  message to the system prompt; the words are the same, but it is part of the footage and director A/B because the
  model reads a system prompt a little differently. `=0` sends today's prompt.
- **Pictures inside the message** (`FRONTIER_TOKEN_INLINE_VISION`): Claude Code reads footage-check sheets and
  photos in one turn instead of one extra turn per picture. PNG/JPEG/GIF/WebP up to 3.7 MB each; anything else uses the
  old route.
- **Answers reused** (`FRONTIER_LLM_CACHE`): the same question about the same footage gets the kept answer. Only
  judgments are kept (footage picks and checks, director, photo picks…), only validated answers, and never script,
  outline, fact-check, descriptions or anything creative. **Redo everything asks Claude afresh.** The same question
  asked twice inside one render always goes to Claude.
- **Footage checks remembered** (`FRONTIER_TOKEN_VERDICT_CACHE`): a clip already judged is not judged again on a re-run
  or in a language version of the same story that cuts the same clip.
- **Repair instead of repeat** (`FRONTIER_TOKEN_JSON`, `…_JSON_SCHEMA`, `…_BEATS_MISSING`): a reply that is cut off or
  malformed keeps its good items and only the missing ones are asked again — not the whole prompt three times. The
  search-plan step re-asks only the beats it left out when they form one run.
- **Director re-draft** (`FRONTIER_TOKEN_DIRECTOR_REDRAFT`): only the stretches that hold a bare sentence are drafted
  again.
- **Fact-check by part** (`FRONTIER_TOKEN_FACTCHECK_CACHE`): after you edit a script only the changed parts are
  checked, and a part that did not answer is asked again alone.
- **Top-up skipped when it cannot work** (`FRONTIER_TOKEN_TOPUP_SKIP`): if YouTube refuses this computer's downloads,
  the Internet Archive added nothing and no candidate can be cut without YouTube, the top-up is not asked.

**Limits**
- A plan limit is waited out, not failed and not paid around (`FRONTIER_TOKEN_LIMIT_WAIT`, below).
- The Opus / 5.5 warning in Models & Keys (above).

---

## When your plan's limit is hit

Claude Code answers "You've hit your session limit · resets 3:45pm" (or weekly, Opus, Sonnet). Before this release
that could end in a crash, silent holes in the video, or — if you had an Anthropic API key — the paid API taking over
without a word.

Now:
- Frontier reads the reset time and **waits for it**, for at most 5 hours 10 minutes. All parts of a render share one
  wait. The log shows `⏸ Claude: …` at each check and `▶ Claude: … is over — going on` at the end; the Studio shows
  *Waiting for your Claude limit to reset at HH:MM*. The job folder holds `claude_limit.json` while it waits.
- A reset further away than that (a weekly limit) is **not** waited for: the step fails with the CLI's own words and
  the Studio says *Your Claude plan's … limit is still hit — Frontier stopped waiting (it resets at …)*. Run the video
  again after the reset; answers already kept are reused.
- **Nothing goes to the paid API** unless you choose *Anthropic API — also when your plan's limit is hit*
  (`CLAUDE_FALLBACK=pay_on_limit`). That is what "Anthropic API" meant before this release, so if you relied on it,
  pick it again. `FRONTIER_TOKEN_LIMIT_WAIT=0` brings back the old behaviour entirely.
- A "rate limit" (too many requests at once) is not a plan limit and is handled as before.
- When only Sonnet's limit is hit, the Haiku jobs above move to Haiku, which has its own limit.

---

## The token saver and the budget

**Token saver** (`FRONTIER_TOKEN_SAVER`, Models & Keys → Claude tokens). `auto` (the default) turns it on only when
Claude Code says your plan is **Pro**; `on` and `off` are yours to choose. When it is on, a video is a little less
rich so that it fits a Pro plan better. It does four things, and only these: at most 3 Claude Code calls at once; no
footage top-up round (the extra pass that looks for more real footage when a film is short of it); at most 4 candidate
photos shown to Claude per photo pick (up to 10 otherwise — a match cut only loses the copies of one photograph); and
director stretches of 210 seconds instead of 150 (fewer, longer director calls). Everything it left out is written in
the video's report. Fewer extras can mean more AI fill instead of real footage — that is why the saver is visible in
the report and `off` removes it. **The saver never touches** the fact-check, the script, or which model an engine uses:
the fact-check diet and Sonnet 5.5 for the 3D / FOLIO / TERRA / MERIDIAN engines are A/B levers in the Lab table, off
until you decide.

**Budget** (`FRONTIER_CLAUDE_BUDGET_USD`). A ceiling per video, at API list prices. `auto` is $4 on Pro, $10 on Max 5x,
$25 on Max 20x and none on the paid API or when the plan is unknown; a number sets it; `0` removes it. Past it, only
**optional** steps are left out, in this order: top-up, re-draft, wide pick, footage-check second look (Gemini answers
it when you have a key, otherwise the first verdict stands), extra photo views. **A video is never stopped by the
budget.** A very heavy film can pass $25 even on Max 20x; then its top-up is left out and the report says so.

Frontier reads your plan from Claude Code's own `~/.claude.json`; it never guesses. If it cannot, set
`FRONTIER_CLAUDE_PLAN` (`pro`, `max5`, `max20`, `team`, `enterprise` or `api`).

---

## Choosing models

Thinking can only be switched off on `claude-sonnet-5`. If you pick **Sonnet 5.5**, **Opus 5.5 / Opus 5**, **Fable**
(or `CC_MODEL=opus`) for Utility, Outline, Script or Claude Code's default model, every step of that kind thinks, and
Opus also counts against your plan's own Opus limit. Models & Keys says so right under the field, with what we
recommend for your plan. These are estimates ("~2× the limit"); the video's Claude report shows the truth.

The token diet never changes the model you pick for the script. Choose it for quality; choose the Utility model for
your plan.

---

## Switches

Set one in `.env` (next to `app.py`; Models & Keys writes the same file), then restart Frontier. `=0` turns a default-on
switch off; `FRONTIER_TOKEN_DIET=0` turns all of them off at once, A/B levers included.

### Master and counting

| switch | default | what it does / what `0` restores |
|---|---|---|
| `FRONTIER_TOKEN_DIET` | 1 | Master. `0` = every token-diet change and every A/B lever off: Claude is called exactly as before this release. |
| `FRONTIER_TOKEN_METER` | 1 | Claude Code answers JSON; `claude_usage.jsonl`, `claude_report.json` and the per-step table in the log. `0` = text output, no files. |

### Per-call policy (lossless)

| switch | default | what it does / what `0` restores |
|---|---|---|
| `FRONTIER_TOKEN_POLICY` | 1 | The per-step settings (thinking, cache, reply cap, Haiku jobs). `0` = every call with today's settings and model. |
| `FRONTIER_TOKEN_THINKING` | 1 | Thinking off on `claude-sonnet-5` for steps that choose and check (never script, outline, grow or the fact-check's web search). `0` = thinking as before. |
| `FRONTIER_TOKEN_CACHE_TTL` | 1 | No 1-hour cache write for one-off prompts; 5-minute cache for loops and repeated system text. `0` = Claude Code's default. |
| `FRONTIER_TOKEN_MAX_OUT` | 1 | Reply cap 1.5× the step's own limit while thinking is off; a cut reply is asked again without it. `0` = no cap. |
| `FRONTIER_TOKEN_HAIKU` | 1 | Haiku 5.5 for focus, variant, description and tags only (Claude Code 2.1.293+). `0` = the model you chose. |
| `FRONTIER_TOKEN_SYSTEM` | 1 | Shared text goes as a separate, cached system prompt. `0` = text and prompt sent as one message. |
| `FRONTIER_TOKEN_CLI_ARGS` | 1 | Extra Claude Code flags a step asks for (turn and budget caps, `--json-schema`) and its web-search limits. `0` = none. |
| `FRONTIER_TOKEN_CLI_VERSION` | (empty) | Empty = `claude --version` once per run. `2.1.296` = assume that version. `0` = never ask (no Haiku, no `--json-schema`). |

### Answers and pictures (lossless)

| switch | default | what it does / what `0` restores |
|---|---|---|
| `FRONTIER_LLM_CACHE` | 1 | Reuse validated answers of judgment steps (`~/.frontier/llm_cache`). Redo asks afresh. `0` = every question asked again. |
| `FRONTIER_LLM_CACHE_DIR` | `~/.frontier/llm_cache` | Where the kept answers live. |
| `FRONTIER_LLM_CACHE_MB` | 300 | Size cap; the least recently used go first. |
| `FRONTIER_LLM_CACHE_DAYS` | 30 | Kept answers expire after this many days. |
| `FRONTIER_LLM_CACHE_MIN_FREE_MB` | 2048 | Nothing is written below this much free disk. |
| `FRONTIER_TOKEN_JSON` | 1 | A malformed or cut reply is repaired, missing items are asked alone. `0` = the old loop (same prompt three times). |
| `FRONTIER_TOKEN_JSON_SCHEMA` | 1 | `--json-schema` for steps that give a schema; only with Claude Code 2.1.290+. `0` = never. |
| `FRONTIER_TOKEN_INLINE_VISION` | 1 | Pictures inside the message, one turn. `0` = the Read tool as before. |

### Plan limit, saver, budget

| switch | default | what it does / what `0` restores |
|---|---|---|
| `FRONTIER_TOKEN_LIMIT_WAIT` | 1 | Wait out a plan limit. `0` = the old behaviour (fail over to the paid API if a key is set, or stop). |
| `FRONTIER_TOKEN_LIMIT_WAIT_S` | 18600 | Longest wait, in seconds (5 h 10 min). A reset further away is not waited for. |
| `FRONTIER_TOKEN_LIMIT_POLL_S` | 600 | Longest gap between checks while waiting; 600 is also the highest value allowed. |
| `CLAUDE_FALLBACK=pay_on_limit` | off | The Anthropic API takes over on a plan limit too. Models & Keys → Claude → *When it fails*. |
| `FRONTIER_TOKEN_SAVER` | auto | `auto` = on only for Pro; `on` / `off`. See above. |
| `FRONTIER_CLAUDE_BUDGET_USD` | auto | Pro 4, Max 5x 10, Max 20x 25, none on the API or an unknown plan; a number; `0` = none. |
| `FRONTIER_CLAUDE_PLAN` | (empty) | `pro`, `max5`, `max20`, `team`, `enterprise`, `api`: says the plan when it cannot be read. |

### Footage, director, fact-check (lossless)

| switch | default | what it does / what `0` restores |
|---|---|---|
| `FRONTIER_TOKEN_FOOTAGE_SYSTEM` | 1 | Picks, search plan and footage check: rules, title and taste in the cached system prompt. System + message is exactly the old prompt. `0` = one prompt. |
| `FRONTIER_TOKEN_FOOTAGE_CATALOG` | 1 | Wide pass and top-up: one cached catalogue of every call's own shots; each message names its own ids; the first call runs alone to warm the cache. `0` = every call lists its own shots. |
| `FRONTIER_TOKEN_TOPUP_SKIP` | 1 | No top-up when YouTube refuses downloads and nothing can be cut without it. `0` = ask anyway. |
| `FRONTIER_TOKEN_BEATS_MISSING` | 1 | A cut-off search plan re-asks only the missing run of beats. `0` = the whole batch. |
| `FRONTIER_TOKEN_VERDICT_CACHE` | 1 | Footage-check verdicts kept in `<job>/footjudge/verdicts.json`; Redo and `footjudge.py <job> --no-cache` ignore them. `0` = every clip judged again. |
| `FRONTIER_TOKEN_DIRECTOR_SYSTEM` | 1 | The director's shared text (title, tools, map rules, house rules) as one cached system prompt per video. `0` = one prompt as before. |
| `FRONTIER_TOKEN_DIRECTOR_REDRAFT` | 1 | Re-draft only the stretches that hold a bare sentence (and those that failed). `0` = every stretch. |
| `FRONTIER_TOKEN_FACTCHECK_CACHE` | 1 | Fact-check answers kept per part. `0` = every part again. |

### Lab: levers that can change what you see (A/B first)

Every lever here is **off** and stays off until its A/B has passed. Turning one on is an experiment on your own video,
not an optimisation. `1` turns it on. `FRONTIER_TOKEN_DIET=0` turns all of them off.

| switch | default | what it changes | what a viewer could notice |
|---|---|---|---|
| `FRONTIER_TOKEN_AB_EFFORT` | off | Claude Code effort `low` for picks, checks, director, footage check; `medium` for sources and the fact-check verdict. | less careful picks and edit |
| `FRONTIER_TOKEN_AB_HAIKU_CHECKS` | off | Every safety check on Haiku 5.5 (`limit` = only while Sonnet's limit is hit). | wrong person or burned-in text let through |
| `FRONTIER_TOKEN_AB_HAIKU_NAMESAKES` | off | The namesake check on Haiku 5.5. | a namesake's footage on screen |
| `FRONTIER_TOKEN_AB_HAIKU_HEADLINES_CHECK` | off | The drawn newspaper page is read back by Haiku 5.5. | a misspelt or wrong headline |
| `FRONTIER_TOKEN_AB_HAIKU_SOUNDBITES_CLEAN` | off | A soundbite's "clean picture" check on Haiku 5.5. | burned-in subtitles or another channel's logo |
| `FRONTIER_TOKEN_AB_HAIKU_SAME_PERSON` | off | Cinema's "is this the named person" check on Haiku 5.5. | a name on the wrong face |
| `FRONTIER_TOKEN_AB_LABEL_BATCH` | off | 24 name-label frames per vision call instead of 8. | different label verdicts |
| `FRONTIER_TOKEN_AB_VISION_SONNET5` | off | Claude Code vision on `claude-sonnet-5` (no thinking) instead of the `sonnet` alias (Sonnet 5.5 on Claude Code 2.1.284+). | different footage-check and label verdicts |
| `FRONTIER_TOKEN_AB_COMPACT_SHOTS` | off | A shot's line in pick prompts is written shorter. | fewer picks understood |
| `FRONTIER_TOKEN_AB_WIDE_VIDEOS` | off | Wide pass and top-up look at the 4 best videos per beat (12 at most) instead of 24. | less real footage on hard stretches |
| `FRONTIER_TOKEN_AB_WIDE_SHOTS` | off | Wide pass and top-up see 10 shots per video instead of 16. | less real footage on hard stretches |
| `FRONTIER_TOKEN_AB_BEAT_QUERIES` | off | The search plan asks for 2–3 searches per beat instead of 2–4. | fewer candidate videos |
| `FRONTIER_TOKEN_AB_SHEET_RESIZE` | off | Contact sheets Claude judges are shrunk to 1568 px. | corner logos and burned-in text slip through |
| `FRONTIER_TOKEN_AB_STRICT_GEMINI` | off | A strict-literal look asks Gemini first (needs a Gemini key). | a wrong shot kept without a second look |
| `FRONTIER_TOKEN_AB_PHOTOFX_VIEWS` | off | Photo picks show Claude at most 6 candidates. | "Claude found no photo" more often |
| `FRONTIER_TOKEN_AB_PHOTOFX_FACES` | off | The match cut takes the face box from the pick, not a second call. | a face off its spot |
| `FRONTIER_TOKEN_AB_FACTCHECK_BUDGET` | off | Each part's web check gets a search/fetch budget and a turn/cost cap (a part the cap stops is asked again uncapped). | a wrong fact left in |
| `FRONTIER_TOKEN_AB_FACTCHECK_TWO_STAGE` | off | Haiku 5.5 gathers the evidence, your script model judges by it. | a wrong fact left in |
| `FRONTIER_TOKEN_AB_FACTCHECK_INHERIT` | off | A language version is compared with its source's checked script instead of being web-checked itself. | a wrong fact left in |
| `FRONTIER_TOKEN_AB_THREED_SONNET` | off | The 3D director and its reviews on Sonnet 5.5 instead of Opus. | 3D quality (cars off the road, backwards crowds, blob dust) |

Any single check can also be moved with `FRONTIER_TOKEN_AB_HAIKU_<KIND>=1` (the step's name in capitals, dots as
underscores: `soundbites.clean` becomes `HAIKU_SOUNDBITES_CLEAN`).

---

## A/B recipes

For anyone who wants to turn a lab lever on. The method is the same for all of them; the levers differ in what they
must not break.

**Method**
1. **Titles.** Two or three real ones: a story you have already made and know well (the only run whose numbers you
   trust), one in another style or language, and — for the levers that act on strict-literal looks — one **strict**
   title (an AI-designed Documentary look, WORKSHOP, NOCTURNE). Fact-check levers need a title that runs the script and
   the fact-check.
2. **Arms.** A = the lossless diet only (every lab lever unset). B = A plus **one** lever. Combine levers only after
   each passed alone; `WIDE_VIDEOS` and `WIDE_SHOTS` multiply, so run them separately first.
3. **Job copies.** Each arm runs in its own copy of the job, started from the same state, without
   `youtube/clips.json` and `footjudge/`. Otherwise the arm that runs second reuses the first arm's clips and verdicts.
   Set `FRONTIER_LLM_CACHE=0` and `FRONTIER_TOKEN_VERDICT_CACHE=0` in both arms, plus `FRONTIER_FAST_PEOPLE_CACHE=0`
   and `FRONTIER_FAST_NEG_CACHE=0` for the photo levers. The script and the voice come from the cache and are shared.
4. **One job, one runner, one render at a time.**
5. **Read the result** from `claude_report.json` and `claude_usage.jsonl` (tokens per step), plus
   `youtube/supply.json` and `youtube/clips.json` (match, verified and judged per pick), `footjudge/hook.json` and
   `footjudge/report.json` (rejected, replaced), `factcheck.json`, and the run log lines "N more shot(s) for M of those
   stretches", "footage top-up: …", "N usable shots logged".
6. **Accept B only if every one of these holds** (B against A):
   - 0 repeated clips; the repeat-footage audit passes.
   - Share of beats with literal footage ≥ A − 3 percentage points.
   - Shots found per wide beat ≥ A − 10 %.
   - Footage-check rejection rate not up by more than 10 %.
   - AI fill ≤ A + 5 percentage points.
   - Photo effects: "Claude found no photo" ≤ A + 2 per video; no wrong person in a manual look at 10 photo scenes.
   - Director: scene count per tool within ±10 %; bare sentences ≤ A.
   - Blind test: three 2-minute excerpts, unlabelled; B loses at most one of the three.
   - The token saving the lever promises is met within ±25 %; otherwise tune it or drop it.
   A lever that misses any one stays off. Script, outline and grow are never part of an A/B.

**Footage levers**
- `COMPACT_SHOTS`: picks per call (`clips.json`) and "footage picks did not parse" lines must not move against A. An id
  the model misreads is dropped silently, so *fewer picks per call* is the warning sign.
- `WIDE_VIDEOS`, `WIDE_SHOTS`: run the story with the most "found nothing" beats first. The wide pass's "N more shot(s)
  for M stretches" and the top-up's "clips added" must stay ≥ A − 10 %. These are high risk.
- `BEAT_QUERIES`: "usable shots logged" and the number of watched candidate videos must stay ≥ A − 10 %.
- `HAIKU_NAMESAKES`: needs Claude Code 2.1.293+ or the Anthropic API. Use a labelled set with known namesakes (a film
  whose name also belongs to a criminal, one where same-subject videos must stay). B must give the same keep/throw-out
  set on ≥ 95 % of videos, throw out no same-subject video and miss no namesake whose shot reaches `clips.json`.
- `SHEET_RESIZE`: the labelled set is the rejected clips of an earlier run that showed corner logos or burned-in text,
  plus about 20 sheets with known burned-in text or subtitles. Run
  `FOOTJUDGE_VISION=claude FRONTIER_TOKEN_VERDICT_CACHE=0 python3 footjudge.py <job> --no-replace` once per arm and
  compare `footjudge/report.json`. Accept only at ≥ 95 % identical verdicts with **every** logo and burned-in-text
  reject still rejected (a viewer sees those).
- `STRICT_GEMINI`: strict titles only, with a `GEMINI_API_KEY`. Re-judge frames where another model once kept a wrong
  street scene or building under a place-specific line; B must reject both. Rejection rate within ±10 % of A, and check
  20 Gemini "keep"s under named people and places by hand.

**Photo, fact-check, 3D and the safety checks**
- `PHOTOFX_VIEWS`: count "Claude found no photo" lines (it already happens on roughly half of the spotlights) and the
  scenes that fell back; photo-pick input tokens in B should be about 0.6 × A (±25 %). Cheap offline replay: keep the
  candidates of each moment, ask with the full list (A) and with the shortened list (B), accept ≥ 90 % the same photo
  and check every difference by eye.
- `PHOTOFX_FACES`: compare the face box the pick gives with the separate face call's box on the same photo: overlap
  ≥ 0.6 on ≥ 90 % of photos, the same "no face" verdict on ≥ 90 %, fewer or equal match cuts falling back to the strip,
  and no face off its spot in the 2–3 match cuts of the three titles.
- `FACTCHECK_BUDGET`, `FACTCHECK_TWO_STAGE`: use a ground-truth set of scripts with known wrong sentences and score
  each arm per sentence (fixed correctly / missed / introduced); two runs per arm, because web search varies. Accept when
  recall of B ≥ A, errors introduced ≤ A, and sentences fixed earlier do not come back. Measure tokens per part, web
  searches per part (≤ 6 with the budget) and seconds. With the budget lever, count the parts a cap stopped
  (`factcheck.json` → `ab.cap_stopped_parts`): more than about 1 in 10 means the caps are too tight. With the two-stage
  lever, `ab.one_stage_parts` lists the parts handed back to the normal check: more than about 1 in 5 means the stage
  prompts need work first.
- `FACTCHECK_INHERIT`: translate a checked script into a second language, seed the translation with the known wrong
  sentences that survived the source's check plus 3–5 translation slips (a changed year, a dropped negation, a swapped
  name). A = full web check of the translation, B = compared with the source. B must fix at least as many slips and wrong
  sentences, and introduce no more errors. It drops the version's own, independent web check — hence the A/B.
- Haiku safety checks (`HAIKU_CHECKS` and each `HAIKU_<KIND>`): run each check offline on a labelled set first, one call
  per item and arm. Newspaper pages: ≥ 20 pages including rejected ones; ≥ 95 % the same verdict, 0 pages with a
  misspelt headline that Haiku accepts. Soundbite pictures: the frames each was judged on plus clips with known burned-in
  subtitles or another channel's logo; ≥ 95 % the same verdict and 0 such clips passed. Same person: names with footage
  descriptions including namesakes and crowds; ≥ 95 % agreement and 0 "yes" where the footage shows someone else. A name
  on the wrong face is worse than none; if a check fails its set, drop it — the saving is small.
- `LABEL_BATCH`: the same verdicts on a labelled set of label frames. `VISION_SONNET5`: footage-check and label verdicts
  against Sonnet 5.5 on the same set. `EFFORT`: director scene counts ±10 %, literal share of picks ≥ A − 3 percentage
  points, footage-check rejections ≤ A + 10 %.
- `THREED_SONNET` (high risk): build the 3D board for the same job in both arms (director, previews, reviews, no final
  render), compare review scores per section, repair rounds and QA flags; then look at three 30-second excerpts of 3D
  from each. Reject on cars off the road, crowds walking backwards or blob dust.

---

## Good to know

- **Windows:** nothing here is Mac-only. The cache lives in your user folder's `.frontier`.
- **Disk:** `claude_usage.jsonl` is a few hundred bytes per call. The answer cache is capped (300 MB by default) and
  writes nothing when the disk is nearly full.
- **Privacy:** the report and the call log hold token counts, step names, model names and timings. They hold no prompt
  and no answer. The answer cache holds answers about footage and checks, on your computer only.
- **A render-farm pod** hands its Claude questions to your computer; it does not use the answer cache or the
  system-prompt split. The pod's own call log and report come home next to the video as `pod_claude_usage.jsonl` and
  `pod_claude_report.json` (the Studio shows the report your computer wrote; the calls the pod handed to your computer
  are in it, the pod's own are in the `pod_` files).
- **Older Claude Code:** run `claude update` once. `--json-schema` (2.1.290), the 5-minute cache setting (2.1.242) and
  Haiku 5.5 (2.1.293) need it; without them Frontier simply keeps today's behaviour for that part.
- **If something looks wrong:** set that switch to `0`, render again and tell us which one it was. If you cannot tell,
  `FRONTIER_TOKEN_DIET=0` is the exact old behaviour.
