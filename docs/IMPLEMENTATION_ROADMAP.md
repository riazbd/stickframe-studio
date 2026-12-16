# Implementation roadmap

Phase A document 8 of 9. Every phase works on `redesign/illustrated-film` (or a branch from it), renders only on the
dev box, stays free-only, publishes nothing and does not touch `main`, production data or infrastructure. Each phase
ends with a short report and waits for the owner's approval before the next one starts.

## Phase A: forensic audit and architecture (this phase)
Deliverables: the nine documents. Done when the owner approves them.

## Phase B: voice first
Why first: every cut, caption and effect hangs on word times, and the voice is the part viewers judge fastest.
1. Pin and record versions: chatterbox-tts, its Hugging Face revision, torch; write them into `result.json`.
2. TTS quality gate: free CPU speech recogniser plus forced alignment on the dev box; word accuracy check; real word
   times replace the estimates. Measure memory and time against the dev box's 1.2 GB limit first.
3. Chatterbox reference fixes: 24 kHz reference, cut on a sentence end, proper resampling (FFmpeg), crossfaded joins.
4. Voice benchmark (document 4 section 6): 4 scripts, blinded files, measured facts.
5. Automated voice selection (owner 2026-12-15: nobody listens; the studio decides): pinned free evaluators, a rule
   fixed before the run, a check against known-worse copies, a style per video. Done: PHASE_B_VOICE_RELIABILITY.md.
Acceptance: the gate catches a deliberately dropped sentence and a repeated word in a test file; the voice and its
per-style settings are chosen automatically and documented with their evidence and limits.

## Phase C: unified timeline (built 2026-12-16: PHASE_C_FILM_TIMELINE.md; earlier plan: PHASE_C_PLAN.md)
1. Convert today's `Timeline` and `sound_plan` into `timeline.json`; prove cut 8 renders the same frames. **Done.**
2. Move the editor and mixer to read only `timeline.json`. **Done.**
3. Timeline validation (document 6 section 2.1). **Done.**
Acceptance: cut 8 re-renders identically from the new path; all existing tests pass. **Met:** the re-rendered cut 8
MP4 is byte for byte the same file; 558 fast tests pass (the one pre-existing clash with the old puppet tests is noted
in PHASE_C_FILM_TIMELINE.md section 4.1).

## Phase D: Creative Director, world bible and asset inventory
1. Creative brief, style catalogue, sameness guard.
2. World bible and asset inventory; painter prompts and planner prompt built from them, not from the desk examples.
3. Production Designer with quota estimates and fallbacks.
4. One new style family beyond night_desk, chosen for what the free renderers do well (likely paper_cutout).
Acceptance: one non-desk test film with its own world, made on the dev box, contact sheet reviewed by the owner.

## Phase E: direction and sound
1. Shot grammar fields (size, angle, look_at, transitions); direction rules as checks.
2. Character choreography: three actions with drawn hands; frame review of each.
3. Audio bible, cue sheet, at least eight music profiles, Foley from props, voice EQ and compression, location rooms.
Acceptance: a test film where every visible action has its sound and the opening title passes the measured readability
check.

## Phase F: critics and the four-topic test
1. Visual, Voice, Sound and Film critics writing findings with evidence.
2. Four films: psychology, business, science, history. Dev box only, never published.
Acceptance: four different worlds and sound beds, all hard checks pass, no blocking critic findings, the owner approves
each film.

## Phase G: release preparation (owner's decision)
1. Security remediation from SECURITY_RISK_REGISTER.md (SR-1, SR-2, SR-5, SR-6, SR-8), each approved by the owner.
2. Merge plan for `main`, with the compose change and re-verification of the dev isolation.
3. A controlled restart of production with `film_publishing_approved` still False until the owner says otherwise.
4. Analytics learning: published results feed the Creative Director's memory of what worked (spec section 16).
Nothing in Phase G starts without the owner's explicit approval, and publishing stays the owner's switch.

## Free-only budget per phase (estimates, to be measured)
| Resource | Free limit | Expected use |
|---|---|---|
| Groq Orpheus | 95 requests, 3,400 characters per day | benchmark: one day's allowance |
| Kaggle GPU | weekly free GPU hours | voice benchmark and painting tests: a few hours per phase |
| Cloudflare Workers AI | daily free neurons (about 36 images configured) | painting fallback only |
| Vision models | free tiers (Gemini free, OpenRouter price-0 models, Groq) | critics: tens of calls per film |
| Dev box CPU and 1.2 GB memory | fixed | recogniser and forced alignment must fit; measured in Phase B step 2 |

Modal stays off (its guard sits at $28 with $28.03 used). No paid API, model or library is added in any phase.

## Risks to the plan
- A free CPU recogniser may not fit the dev box's memory limit; fallback is to run alignment on Kaggle with the voice
  run.
- Free vision models change names and limits often; the critics need the same multi-model fallback the judge has.
- Kaggle GPU quota is weekly; voice and painting tests compete for it.
