# Build status

Last updated: 2026-12-09. A session that resumes work starts here.

## Phases

| Phase | State | Notes |
|---|---|---|
| 0 Audit | done | Python 3.12, FFmpeg 9.0.1 (winget), Node 24; reference repo studied (`docs/REFERENCE_RESEARCH.md`) |
| 1 Foundation | done | FastAPI + SQLite (2 migrations), local guard, keyring secrets, path confinement, logging with redaction, daily DB backup |
| 2 Providers | done, **live-tested** | OpenRouter, Cloudflare and Gemini verified with real calls; NVIDIA authenticated but its models are unverified by design |
| 3 Story engine | done | Ideas and scoring, scripts with local checks and per-segment rewrite, rule and AI storyboards, versions, export/import |
| 4 B1 style | done, reviewed on a sample render | See "Visual review" |
| 5 B4 style | done, reviewed on a sample render | See "Visual review" |
| 6 Animation engine | done | Rigs with IK, keyframes, retiming, transform keyframes, deterministic renderer, scene checkpoints |
| 7 Audio and captions | done | Narration processing, procedural SFX/ambience/music, mixer (−14 LUFS, ≤ −1 dBTP), burned captions, SRT/VTT |
| 8 Editors | done | 12 pages; Animation Studio with timeline, keyframes, undo/redo, autosave |
| 9 Production engine | done | Persistent queue, pause/cancel/retry/resume, restart recovery, QC, preview/opening/final/scene renders |
| 10 Analytics and publishing | done | Human review gate, SHA-checked package export, thumbnail, manual and CSV analytics |
| 11 Testing | done | 55 fast + 2 slow render tests + 4 live tests passing |
| 12 Release | done | install/start/stop/doctor/build scripts, docs, release folder, sample projects |

## 1. Implemented and verified

Verified by automated tests, real runs or looking at rendered output.

- **Tests:** `pytest -m "not slow and not live"` gives **55 passed**. `pytest -m slow` gives **2 passed**: B1 and B4 final renders, each checked with ffprobe:
  - 1080×1920, h264, yuv420p, 30/1 fps;
  - AAC 48 kHz, and duration matching the timeline;
  - approval refused for synthetic narration, package export refused without approval;
  - a second render reusing every scene checkpoint.
- **Security tests:**
  - path traversal blocked;
  - secrets never returned by the API, and masked and redacted in logs;
  - Host and header guards;
  - FREE_ONLY_MODE cannot be changed;
  - limit caps enforced;
  - `/files` confinement;
  - style mixing rejected in storyboard edits and studio draft frames.
- **Router, against a mocked network:**
  - first eligible free provider used, with the key never in the URL;
  - 429 falls back to Cloudflare;
  - 402 demotes the model and nothing is paid;
  - a cache hit makes no request;
  - local quota stops requests;
  - UNKNOWN models are never called;
  - an honest error when nothing is eligible.
- **Gemini TTS, with a fake client:**
  - consent gate and model allow-list;
  - WAV conversion and request shape;
  - quota.
- **API end-to-end** (B1 and B4), through:
  1. project, idea, script and approval;
  2. rule storyboard and approval;
  3. placeholder narration and timeline;
  4. studio frames, including a draft with a transform keyframe;
  5. export, then import with audio.
- **Restart recovery:**
  - RUNNING and paused jobs become FAILED with a retry note;
  - auto-resume re-queues them;
  - retry works;
  - the database backup is readable.
- **Launchers, run on this machine:**
  - `python -m backend` serves the UI at 127.0.0.1:8765;
  - `stop-studio.bat` stops it gracefully (exit 0, PID file removed);
  - shutdown without the header is refused (403);
  - `doctor.bat` passes every check;
  - `build.bat release` builds the UI, runs the tests and creates `release\StickFrameStudio`.
- **UI:** a production build (`tsc -b && vite build`, strict). Headless-Chrome screenshots of Dashboard, Studio, Storyboard, Audio, Settings, Publishing and Assets were reviewed.
- **Sample projects:** `prj_sample_b1` and `prj_sample_b4` were built with `scripts/make_samples.py`, and their final videos are in `renders\prj_sample_b1\…\final.mp4` and `renders\prj_sample_b4\…\final.mp4`.
  - Technical QC passes everything except `narration_real`. That is expected: no Gemini key was available, so they use the synthetic placeholder voice and are flagged *not for publishing*.
  - Measured render speed on this machine: B1 about 2.2× real time, B4 about 3.1× real time (final sample renders).

### Visual review (contact sheets at 1 fps, plus full-size frames)

The first sample renders showed four defects, all fixed and re-rendered:

1. **B4:** close shots framing a light put the lead's face on the caption band. The planner used a wrong head height and never checked captions. It now uses the rig's real head height and keeps the face centre at or above 62% of the frame height on Shorts, with a regression test.
2. **Storyboard keywords** matched substrings: "flashlight" became a lamp, and "three times" became a clock. They now match whole words, with a regression test.
3. **B1/B4 brain prop** read as a red spiky blob. It was redrawn as a recognisable brain, using a new `flesh` fill.
4. **Captions** could end with one orphan word. Two-line captions are now balanced, with a test.

Infrastructure fixes found along the way:

- Preview caches were not keyed on the renderer version, so drawing changes never showed. `RENDERER_VERSION` now keys the previews and the checkpoints.
- Aborted renders now delete their partial segment.

Both samples were reviewed again after the fixes.
- **B1:** the paper, ink, marker accents and hand-lettered type match the style.
- **B4:** the half-shadow poster opening, the practical lights, the gloved hands on the flashlight and the captions clear of faces match the style.

This is a style-fidelity check by the developer, **not** the human publishing approval. Each episode still needs its own review in Publishing Studio.

## 2. Live provider tests (run 2026-12-09 with the user's keys)

Connection tests in the app all pass, and `pytest tests/live -m live` (with `STICKFRAME_LIVE_TTS=1`) gives **4 passed**.

| Provider | Result |
|---|---|
| OpenRouter | Connection ok (0/1000 free requests used). Real JSON reply from `openrouter/free` in 3.4 s. Sync imported 13 free text models. |
| Cloudflare Workers AI | Connection ok with the scoped token. Real JSON reply in 1.4 s, 3.2 neurons. Sync priced 12 models as FREE_WITH_LIMITS from Cloudflare's catalog. |
| Gemini TTS | Connection ok. Real synthesis: 2.78 s of 24 kHz audio with the Kore voice. Voice list returns 50 voices. |
| NVIDIA | Connection ok, 33 models listed. **Not used for generation**: its models stay UNKNOWN until the user verifies them (no published free terms). |

The live run found five bugs that the mocked tests could not catch. All are fixed and covered by new tests (53 fast tests now):
1. **Gemini:** the SDK called API version `v1`, where TTS models are not listed (404). It is now pinned to `v1beta`.
2. **Gemini:** a temporary SDK client was garbage-collected mid-request ("client has been closed"). The client is now held for the whole call.
3. **Cloudflare test:** it read account details, which a correctly scoped Workers-AI-only token may not do (403). It now checks Workers AI access instead.
4. **Cloudflare model:** the seeded model `@cf/meta/llama-3.2-1b-instruct` was retired on 2026-11-20 (410). It was replaced by `@cf/google/gemma-4-26b-a4b-it`, verified by a live call. Gone models (404/410) are now taken out of routing automatically, and sync reads prices from the catalog.
5. **Cloudflare replies and OpenRouter sync:**
   - newer Cloudflare models reply in an OpenAI-style `choices` shape that was read as empty; both shapes are now parsed, and Cloudflare's own neuron count is used;
   - OpenRouter sync treated a missing `request` price as paid and imported nothing; the free rule is now "prompt and completion listed and zero, every other listed price zero, text output".

### Model ranking (2026-12-09)

The free OpenRouter and Cloudflare models were each asked for the real B4 Short script prompt (1600-token answer budget). Replies were checked with `ScriptDoc` and `check_script`. Then the narration of the top replies was read and compared. Provider order is now OpenRouter → Cloudflare → NVIDIA.

| Provider | Order | Model | Result |
|---|---|---|---|
| OpenRouter | 0 | particle-ai/particle-1:free | 8/8 checks, strongest twist; 9–48 s. Often 429 upstream, which fails fast to the next model. |
| OpenRouter | 1 | nvidia/nemotron-3-ultra-550b-a55b:free | 8/8 checks, best-written script; slow (33–109 s). |
| OpenRouter | 2 | nvidia/nemotron-3.5-super-vl:free | 8/8 checks, 12–14 s. |
| OpenRouter | 3 | nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free | 8/8 checks, 13–21 s, more generic. |
| OpenRouter | 5–8 | openrouter/free, gemma-4-31b, gemma-4-26b, nemotron-3.5-lightning | Fallbacks. The gemma models were rate-limited in every attempt and are untested. |
| OpenRouter | off | muse-ember-1.1, lfm-3-1.7b, flint-v1.1, flint-latest | Spend the whole budget thinking even with the allowance. |
| OpenRouter | off | scaledown/toolcall | Tool-call-only model that rejects JSON replies. |
| Cloudflare | 0 | @cf/mistralai/mistral-small-3.1-24b-instruct | 8/8 checks twice, 11–15 s, 42–53 neurons. |
| Cloudflare | 1 | @cf/openai/gpt-oss-120b | 8/8 checks, 28–31 s, about 110 neurons. |
| Cloudflare | 2–4 | llama-3.3-70b, gpt-oss-20b, llama-4-scout | llama models write short choppy scripts (duration warning); gpt-oss-20b ran out of budget once. |
| Cloudflare | 6–9 | gemma-4-26b, gemma-sea-lion, glm-4.7-flash, qwen3.8-27b, qwen2.5-coder | Ran out of budget thinking, truncated replies, or not meant for scripts. |
| Cloudflare | off | llama-guard-3-8b | Safety classifier, not a chat model. |
| Cloudflare | off | llama-3.2-11b-vision | 403: needs Meta's licence accepted on the account. |

Fix from this run: OpenRouter reasoning models returned nothing because their thinking used the whole budget (`reasoning_tokens` equal to `max_tokens`). Requests now carry a capped thinking allowance on top of the answer budget, and an empty `finish_reason: length` reply now reports a clear error. A real router call answered through the new order (particle-1 hit 429, then nemotron-ultra answered). There are now 55 fast tests.

Still not exercised live: AI generation of a full script and storyboard, and full-episode Gemini narration (`Generate all`). The code paths are the ones tested above.

## 3. Known limitations

- **No real voice in the samples:** the sample videos use the synthetic placeholder voice, so they cannot be approved or published until real narration replaces it.
- **Rule-built storyboards** are serviceable but plain:
  - headlines are truncated narration lines;
  - one character per scene;
  - B4 threats appear only when the script names one.

  The AI storyboard path (needs a key) or manual edits give better results.
- **Speed not measured on the target:** render speed has not been measured on the 6 GB i3. It will be slower than the 2.2–3.8× real time measured here.
- **NVIDIA models stay UNKNOWN** until the user verifies them, because NVIDIA publishes no per-model free-tier terms.
- **No automatic upload:** publishing produces a package for manual upload in YouTube Studio, by design.
- **Captions:** Latin-script fonts only. Text in other scripts is flagged by QC (`caption_glyphs`).
- **B4 close shots** that frame a light can leave a lot of dark wall above the character. The face is now always clear of captions, but such shots are framed lower than a human would frame them.
- **The Studio** edits one scene at a time. There is no multi-scene timeline view.

## 3b. All-styles programme (started 2026-12-09)

The owner asked for all 18 reference styles (A1–A9, B1–B9). The plan, the architecture decision and the per-style definition of done are in `docs/STYLE_ROADMAP.md`.

**Phase 0a, scene painter: backend done and live-tested.**

- **What was built.** `backend/painting/` covers:
  - a Modal worker (FLUX.2 [klein] 4B, Apache-2.0, L40S);
  - the Cloudflare flux-1-schnell fallback;
  - the money guard: StickFrame's own monthly cap of $12, plus a workspace ceiling of $28 read from Modal billing;
  - per-place paintings shared by every scene at that place;
  - attach-at-render, so a new painting invalidates that scene's checkpoint.
- **API and settings.** API: `/api/painter/status`, `/api/projects/{pid}/paintings`, `/paint` and `/image`. Settings key `painter`. Optional keyring names `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET`; without them the PC's Modal login is used. Neither is ever returned.
- **Tests.** Tests never reach the real Modal login. There are 4 new tests, and **59 fast tests pass**.
- **Live run.** On the B4 sample: the first deploy, then 2 places painted in one batch (203 s wall with a cold container, model load 12 s, about $0.13 by the conservative wall-clock estimate). Frames were rendered side by side with the hand-built backgrounds and reviewed.
  - The painted hallway and alley are far richer.
  - Night stays legible.
  - The B4 cast reads clearly on top.
- **Issues seen in that review, now fixed (2026-12-10).** Details are in `docs/PAINTER.md`, "How a painting fits the scene".
  1. *Set props clashing with painted architecture.* A static set piece (a door nobody opens, a lamp nobody switches) is no longer drawn on a painted scene. Instead it is named in the painting prompt; the repainted hallway now has its own floor lamps.
  2. *Painted lamps ignoring light events.* At night and dusk, painted lamps are detected. The scene's main light moves onto the strongest one, and the lamps dim with it when it flickers or goes off. This was checked on rendered frames: the lamp is lit, goes dark at the flicker dip, then comes back.
  3. *Scale against deep perspective.* Prompts now fix a level camera at standing eye level, the horizon slightly above the middle, an open floor in the lower third, and human scale.
  - **Legibility.** The first paintings had heavy black line work that swallowed B4's thin black limbs. The prompt now asks for calm, lower-contrast scenery with soft, coloured contours. B4 also grades paintings slightly (less contrast, small night lift, slight softening) and gives each character a soft actor light. The light-map floor on paintings is 0.5.
- **Live re-run.** Both places were repainted with the new prompt in one warm batch: 34 s, about $0.03. Frames were reviewed: the cast reads clearly, the horizon sits mid-frame, and the night is moody but legible.
- **Cloudflare painter bug, found by a live call.** The endpoint rejects `seed` with HTTP 400, so the fallback would have failed every time. The field was removed. A live call returned 1024×1024 for 249.6 neurons, and a test now pins the request body.
- **Painter UI.**
  - **Settings → Scene painter:** painter order, Modal spend against both limits, "Read Modal's bill", Cloudflare pictures today, and the limits.
  - **Storyboard → Places:** a thumbnail per place, Paint / Repaint, and a version picker (`POST …/paintings/{id}/activate`).
  - **Scene editor:** Place name and Painted background.
  - **API keys:** help text for the optional Modal token fields.
  - **Previews:** Studio and Storyboard previews now show paintings; before, only the final render did.
- **Storyboards.**
  - The AI storyboard prompt asks for a `location` and for reusing it while the story stays in one place.
  - The sanitiser cleans `location` and removes any model-supplied `painting`.
  - The rule builder changes place only on an explicit place noun ("bedroom", "alley"). Weak cues like "footsteps" no longer send a house story into an alley.
- **Hardening.** A painting reference is only honoured when the studio attached it, and only for a `.png` inside `projects/<id>/paintings/`.
- **Tests.** 6 new tests (10 painting tests in total). `RENDERER_VERSION` is now 1.0.4.
- **B1 is never painted.** Its grammar is near-white paper.

**Known gap.** A prop that an event touches stays code-drawn wherever the storyboard put it, so a door opening in the middle of an alley still floats. Good storyboards (place names, the right template) avoid this. A later step could snap touched doors and windows to painted walls.

**Phase 0b, platform: done (2026-12-10).** The guide for new styles is `docs/ADDING_A_STYLE.md`.

- **Style traits.** Styles declare `StyleTraits`: engine, look colours, character height, lit or flat, default time of day, preview background and lights, prop reveal, opening scrim, rule-builder profile, idea keywords, publish category, and variants. The platform reads these instead of checking ids.
  - This covers the scene runtime, previews, the rule builder, idea scoring and publishing. The thumbnail title moved into each style (`thumbnail.py`).
  - The storyboard schema accepts any registered style, and still never mixes styles.
- **Variants.** Variants are stored as `settings.style_variant`, validated against the style. They reach rendering via `style_for(project)` and `RenderRequest.style_variant`, and are part of the scene render hash.
- **UI.**
  - Create Episode has a style gallery grouped by engine, with a thumbnail per style (`GET /api/styles/{id}/thumb`) and a variant picker.
  - Badges take their colours from the style card.
  - The Asset Library and Analytics list styles from `/api/styles`.
  - Fixed: the Asset Library opened on B1 even inside a B4 project.
- **Guard.** `tests/test_platform.py` fails on any quoted style id outside `backend/styles/` or in the UI. **69 fast tests pass; the slow B1/B4 render tests pass.**
- **Not done here, on purpose.** The shared `backend/styles/kit/` package will be created with the first helper two styles actually share (expected with B9), rather than as an empty shell.

**Phase 1, B9 Whiteboard Animation: implemented (2026-12-10).** Package: `backend/styles/b9/`. The shared pen kit is `backend/styles/kit/`.

- **One pen per canvas.** Figures, objects, handwritten labels, underlines and arrows are owners in one serial writing queue (`kit/pen_schedule.py`).
  - Pacing is set beat by beat. Each group of nearly simultaneous onsets runs at the slowest speed that keeps it from lagging the next beat by more than 1.4 s. Catching up is capped at 2×; editor operations and the cut allow up to 3.2×.
  - The canvas holds the finished drawing for 1 s before every cut and at the end.
  - Each scene has a stroke ledger (`style.stroke_ledger`). The plan check verifies that concurrency is 1.
  - The style draws everything in `draw_background_dynamic`; its per-element hooks are no-ops.
- **Figures and objects.** Round-headed figures are a fixed, ordered list of paths, rebuilt from the skeleton every frame, so they keep acting while drawn. Objects are the shared prop geometry drawn as outline paths, red only for accent roles.
- **Lettering.** Single-stroke hand printing from a Hershey-derived pen alphabet. Its notice ships in every B9 export: `licenses/HERSHEY_NOTICE.txt`, plus a credit line.
  - Big letters are written faster per unit.
  - Wrapping is balanced, so there is no orphan word.
- **Captions.** Gray, handwritten with the same alphabet, one static line, no panel or outline (new hook `draw_caption`). Text the alphabet cannot write falls back to the gray Caveat caption style, and the plan check reports it.
- **Editor drag.** New style-only action `drag`, enabled by `traits.extra_actions`; it is not offered to B1 or B4.
  - Sequence: select (dashed box with handles, pointer), continuous move of the same owner, land, release. The UI exists only during the operation, and the pen pauses for it.
  - Every film gets at least one drag. If none is planned, a finished label is written on clear canvas off its place and then dragged home.
- **Canvases across scenes.** With `background.continue_canvas`, a scene keeps the previous scene's finished ink as `predrawn` elements at their end positions. An element with the same ref and identity continues instead of being redrawn. Linking runs in `finish`, at render time and in previews. Otherwise the scene is a clean cut to a fresh canvas.
  - UI: "Continue the previous shot's canvas" checkbox in the scene editor.
- **Offline draft (`rule_draft`).** Scenes are paired into canvases: first the figure and object with a label, then an arrow, the result and its label. The layout uses the real ink bounds, vertical in portrait and lateral in landscape.
- **Sound.** New original procedural music profile `tiptoe`. Cues are only restrained clicks for select and release plus a few state cues; there is no pencil bed.
- **Platform hooks added.** `extra_actions`, `canvas_continuation`, `draw_caption`, `motion_profile` (pen activity counts as motion in QC), `storyboard_notes`, `rule_draft`, `link_scenes`, `finish_film`, `license_files`. All are documented in `docs/ADDING_A_STYLE.md`.
- **Tests.** `tests/test_b9.py` has 10 tests: one pen, pacing, drag movement and UI lifetime, action gating, glyph coverage, balanced wrap, pen captions, motion density, continued canvases, white canvas and music. `RENDERER_VERSION` is 1.0.5.
- **Sample (2026-12-10).** `prj_sample_b9`: 26.1 s, 1080×1920, rendered in 76 s (2.9× real time), QC passed. Narrated by Kokoro (am_michael), because the Gemini free daily quota was spent. Reviewed at 1 fps: one pen at a time, drag UI visible, canvases carry across scenes, every scene finished before its cut.
- **Gemini TTS hardening.** The free tier allows only 10 requests a day for gemini-3.8-flash-tts. The SDK silently retried the 429s for minutes, which looked like a hang. Retries are now off (`HttpRetryOptions(attempts=1)`), so the 429 surfaces as `QuotaExhausted`. Each call also has a wall-clock deadline on a daemon thread (test `test_hung_call_times_out`). `make_samples.py --placeholder` skips Gemini.

**Kokoro local narration fallback (2026-12-10, owner's decision; overrides prompt.txt's Gemini-only line).**
- `backend/providers/kokoro_tts.py`: Kokoro-82M v1.0 through kokoro-onnx on CPU, offline and free. Model files are in `models/kokoro`, downloaded by `scripts/get_kokoro.py` and checked against pinned hashes. A Gemini voice maps to a Kokoro voice of the same gender (af_heart or am_michael by default, settable). Gemini audio tags become punctuation.
- When Gemini raises `QuotaExhausted` during **Generate all**, the whole project is re-voiced with Kokoro, including segments Gemini already made; locked and imported segments are kept. After that the project stays on Kokoro (`segments_service.project_engine`). Setting `tts_fallback_kokoro` (default on) controls this.
- QC counts Kokoro as real narration. Publishing credits name Kokoro-82M, and the synthetic-voice disclosure covers it. The UI has a Settings → Voice panel and a "Kokoro voice (local)" segment badge, and `/doctor` has a `kokoro` check.
- Licenses are in `docs/REFERENCE_RESEARCH.md`: the model is Apache-2.0; phonemizer and espeak-ng are GPL-3.0, fine for local use.
- Tests: `tests/test_kokoro.py` (4): whole-video switch, the fallback-off path, text and voice mapping, and a real synthesis when the model is installed. On this machine Kokoro runs at about 2.5× real time.

## 4. Remaining work

- Generate one full episode with AI script, AI storyboard and Gemini narration, then review it.
- Replace the sample narration with Gemini voices, re-render, and do the human review in Publishing Studio.
- Measure render time and memory on the 6 GB i3 target. If needed, lower the default preview scale or CRF preset for that machine.
- Optional improvements:
  - richer rule-based headlines (short noun phrases);
  - B4 threat insertion when danger is implied;
  - a multi-scene overview in the Studio.

## Agency (autonomous channel manager), started 2026-12-11
Design: `docs/superpowers/specs/2026-12-11-autonomous-agency-design.md`. Code: `agency/` (`python -m agency status|check|tick|produce|review|report|import-keys`).
- It drives StickFrame through its local API: ideas, script, storyboard, voice (Gemini, then Kokoro), final render with QC, thumbnail and metadata.
- It uploads to YouTube scheduled into UTC slots (`playbook.PUBLISH_SLOTS_UTC`) with `containsSyntheticMedia` set, and pins a comment once the video is live.
- It measures views, retention and subscribers (YouTube Analytics), runs daily research on outlier videos per niche, and sends a daily Telegram report.
- The weekly review re-weights niches, kills losers, writes LLM lessons into every later script, and can open a new niche.
- Credentials were imported from the retired studio project into the keyring as YOUTUBE_OAUTH, TELEGRAM_*, YOUTUBE_API_KEY, KAGGLE_*, HF, GROQ, MISTRAL, FREESOUND and PIXABAY.
- New `POST /api/ai/complete` (free-only router) serves the agency's analysis steps.
- Scheduler: `scripts\install_agency_task.bat` registers the hourly `agency-tick.bat`.
- Tests: `tests/test_agency.py`.

### Agency quality gates and server deploy (2026-12-11, later)
- `agency/packaging.py` uses the LLM to write the title (60 chars or fewer), description, search tags, 3 hashtags, the pinned comment and the thumbnail text. It cleans and clamps all of it and falls back to StickFrame's own metadata when the LLM fails.
- Length:
  - Projects ask for `min_s` 46 / `max_s` 56, because models write about 20% short.
  - The factory retries scripts under 98 words up to 4 times.
  - It rejects renders under 30 s.
- Storyboard fixes:
  - AI storyboards must cover every narration segment (`builder.generate_ai`). A storyboard missing segments once rendered a 4.6 s video that still passed QC.
  - The prop `state` field now accepts words like "screen_on" or "hidden" (`PropPlacement._coerce_state`).
- `agency/judge.py` is the visual judge. A free Gemini/Gemma vision model scores a 12-frame grid.
  - A failing video is `rejected`, and its suggested fixes go into the next script's notes.
  - If the judge is down, the video is marked "unjudged" and publishing is not blocked.
- `agency/storage.py` handles disk:
  - After a render it keeps only `final.mp4`.
  - After upload it purges the project's media. Failed or rejected media goes after 2 days.
  - Previews go after 7 days, and logs are capped at 2 MB.
  - Production stops at the `AGENCY_DISK_BUDGET_MB` budget (default 3000).
- `agency/backup.py` writes a weekly gzipped SQL dump of both databases (about 55 KB) to one Drive file, updated in place. It uses the `drive.file` scope, credential `DRIVE_OAUTH`.
- New CLI commands: `pause`, `resume`, `reject <id>`, `storage`.
- Server (VPS `timeline-vps`, /opt/projects/stickframe):
  - Built from `deploy/Dockerfile` with `deploy/compose.yml` (2 CPUs, 3 GB, no host ports, on the riaznur_proxy network).
  - `deploy/run.sh` keeps the server up and ticks hourly.
  - Secrets live in `secrets.env` (mode 600), built from the local keyring by `scripts/deploy_vps.py --secrets`.
  - `STICKFRAME_HOST`/`AGENCY_API` env overrides were added for the container.
  - Caddy serves `studio.riaznur.com` behind basic auth and rewrites Host to 127.0.0.1.

### Shorts quality pass and VPS go-live (2026-12-11, evening)
- Motion QC: `pipeline.episode_timeline()` retimes scenes to measured narration, then re-runs the style's
  `ensure_motion_density`; the QC handler measures those same rendered scenes (it measured the un-retimed storyboard
  before). B1 density fills gaps over 2.2 s (`SAFETY` 0.3) because compiled motion counts gesture easing as still.
- `shorts_layout` (every style, fmt short) now runs *before* motion density and: drops >4-word texts; moves props
  parked on a figure 0.24 to the side (furniture exempt); gives each scene an expression-matched pose (never the same
  twice in a row); frames with shots instead of `camera.zoom` (the runtime keyed camera.zoom at t=0, turning push-ins
  into pull-outs): wide 1.4 for every scene, plus a 2.0 close-up halfway through every other scene, with scene keywords
  ended at the cut.
- B1 Shorts captions 84 px (was 64). RENDERER_VERSION 1.0.9.
- Agency: playbook rule 5 says "text" is spoken words only; `factory.stage_lines` rejects scripts that narrate stage
  directions (2+ lines with appears/flashes/on screen/quoted UI text). MIN_WORDS 70; render floor 20 s plus a
  narration-coverage check from timeline.json.
- Judge on the "Sunk Cost at the Gym" re-render: 6.1 pass (match 9, clarity 8, variety 3); before: 3.25.
- VPS: `deploy_vps.py --state` drops the `paused` flag and Windows media paths from the agency.db snapshot. The PC is
  paused (`python -m agency pause`); the server is the only publisher.

### VPS first day fixes (2026-12-11, night)
- First VPS upload: v1796993418 "Zeigarnik Effect: Why You Can't Stop Checking" (B1, 31 s, judge 6.8) -> YouTube I918KPdcmsY, public 17:30 UTC.
- Daily cap split: `MAX_PRODUCE_PER_DAY` (6 good) and `MAX_ATTEMPTS_PER_DAY` (12 incl. failed/rejected); skips are logged ("daily cap reached").
- Stage-direction repair: factory rewrites only the flagged lines via `/script/revise-segment`, moves the original wording into the segment's `visual`, saves a new revision (`Factory._repair_stage`).
- `MIN_WORDS` 60 (free models land at 57-65 words).
- Frame sheets: judge saves its 3x4 grid to `work/data/sheets/<vid>.jpg` (last 30 kept); each upload sends it to Telegram (`telegram.send_photo`).
- B4 density bug: a scene with no threat prop and no character stopped filling gaps (loop broke on the first empty choice). Now rotates through all choices, falls back to `prop_shake`. RENDERER_VERSION 1.0.10. Verified on rendered frames (lit and unlit empty street scenes).
- Known: B4 medium-shot plan can crop the top of a tall prop (streetlight head) in empty scenes.
- Measured-gap fill: `pipeline.fill_measured_gaps()` runs after `ensure_motion_density` and adds react/step_back/shrug,
  prop_shake/prop_bounce or light_move inside any window the compiled-motion QC still measures as still (planned
  prop_state/glow events do not register). RENDERER_VERSION 1.0.10. Verified on the 3 failed B4 projects.
- Audience: English only, mainly US (`playbook.AUDIENCE_RULES`, research `regionCode=US` + `research.is_english`,
  US prime-time slots 16:00/20:00/00:30 UTC). Cap counts from `CAP_COUNTS_FROM` (VPS go-live). Daily Telegram report
  shows results only (no raw error lists).

### Agency-first plan and model upgrade (2026-12-11, late)
- `docs/AGENCY_PLAN.md` replaces the fixed style-phase order: work is chosen by income impact; styles are a catalogue.
- Agency now paints: `Factory._paint()` runs the painter after the storyboard for paintable styles (B4 today); any
  failure only logs "painting skipped" and the hand-built background renders. Modal token moved to keyring and
  pushed to the VPS; Modal cap $26 (studio project retired). Test: `test_painting_step_never_blocks_a_video`.
- `backend/painting/kaggle_painter.py`: free Kaggle T4 batch painter (push private kernel with base64 JSON jobs, poll,
  download PNGs, pause until Saturday when the weekly quota is used). Kaggle auth is Bearer (KGAT token), live-checked.
  Not in the painter order yet: model template pending the bake-off; this week's 30 h quota was already used.
- Image bake-off on Modal (same 6 prompts, seed 7): FLUX.2 klein (baseline) vs FLUX.3 image klein vs Qwen-Image-2.1
  Lightning (4 step) vs MiniMax-H3-Image (H200). Result: see decisions log in AGENCY_PLAN.md.
- Bake-off result (frames in the scratchpad, decisions in AGENCY_PLAN.md): MiniMax-H3-Image first (own monthly share
  `painter.h3_cap_usd_month` $18), Qwen-Image-2.1 Lightning second, Cloudflare third. Painter app v4 on Modal has two
  classes (`PainterH3` on H200, `Painter` Qwen on L40S, tiled VAE for 1152x2048); `modal_client.paint(model=...)`;
  `budget.best_model()`; per-model ledger keys `YYYY-MM:<model>`. Modal rates refreshed (L40S 1.99, H200 4.99).
- Paint prompts never name people (kit `scrub()` + positive "deserted" wording); `painting/picture_check.py` asks free
  Gemini vision "person/text?" per painting; rejected ones get one repaint on a new seed, then the next painter.
- Viewpoints: `service.views_for()` gives a place up to 3 views (`key~1`, `key~2`, painted from the main view);
  `attach()` alternates them over the place's scenes.
- B4 Shorts captions 88 px with a 7 px outline (was 60/4), headline 100 px; B4 `head_min` 0.27 keeps faces below the
  caption band. RENDERER_VERSION 1.0.11.
- Prop states are numbers: `PropPlacement._numeric_state` turns model words into 1.0/0.0 (a phone "glowing_coral"
  screen crashed a B4 render). Ticks close rows left in "producing" by a restart.

## Handoff to Claude Duet; the VPS is test bench + production (2026-12-12)
- Private repo `riazbd/stickframe-studio`. `DUET.md` is the handoff brief.
- Push to main → workflow `test-and-deploy` → `deploy/ship.sh` on the VPS: UI build (node container), new image,
  fast tests inside it (103 passed, 1 skipped), swap, health check with automatic rollback. Docs-only pushes don't
  restart production.
- Dev box `stickframe-dev`: ttyd browser terminal at https://studio.riaznur.com/term/ (Caddy, same login).
  - `/src` is a git clone that can push, via a VPS deploy key.
  - `/work` is scratch, `/prod` is the live work dir.
  - Limits: 1 CPU, 1.2 GB.
- Workflows `vps` (run a host command) and `modal-painter` (modal deploy). GitHub secrets: the VPS ssh key and the
  Modal token.
- Lesson: git drops empty dirs; `assets/*` keep `.gitkeep` (the server's startup mkdir under /app fails without them).

### B4 storytelling, part 1 (2026-12-11, Claude Duet)
- Place follows the narration: `builder.ground_places()` runs on AI and rule storyboards. When a scene's narration names a
  place the style has (PLACE_NOUNS), the template switches to it and `background.location` takes the narration's own
  words ("basement with no windows"). Scenes whose narration names no place keep the model's choice.
- Negated features are not painted: `kit.place()` turns "with no windows" into "windowless, solid bare walls all
  round" and drops the feature from the template's stock description and from the composition sentence.
- No repeated text in B4 Shorts: style trait `drop_spoken_text` (B4 only). `finish(..., narration=)` removes texts
  whose words are mostly spoken in that scene (captions show them); an opening with no title left loses its scrim.
- B4 storyboard notes ask for two to four distinct places across a video, taken from the narration.
- Tests: `tests/test_b4_story.py` (5). Fast suite 108 passed, 1 skipped; slow renders 2 passed (run outside the VPS).
  Judge score not measured yet: watch the next B4 videos in the tick log.
- Still open from backlog item 1: fit figure scale and ground line to the painting's perspective.

### Strategist follows the judge (2026-12-11, Claude Duet)
- Rejected videos never counted toward a niche's sample, so a niche whose style fails the judge (B4 "rules") kept
  winning the exploration slot. `strategist.judge_failing()`: last 3 judged videos all rejected. `pick_niche()` then
  leaves that niche out, except a 15% probe that picks it on purpose so a fix to its style still gets judged. One pass
  ends the failing state. Test: `test_niche_failing_the_judge_gets_only_a_small_share`. Fast suite 109 passed.

### Figures: far arm and B1 face (2026-12-11, Claude Duet)
- Why the figures looked odd: in profile the far arm hangs along the torso, so the body read as two parallel lines and
  the far hand landed on the hip or thigh like a button (B1 and B4). B1's eyes and mouth were tiny dots pushed to the
  edge of the head.
- `rig.far_arm_visibility()` measures how far the far elbow and hand sit from the torso and thighs; in profile
  (side > 0.6) B1 and B4 fade the far arm out when it hangs behind the body and fade it in as it swings clear (no popping).
- B1 face: features moved toward the centre and enlarged (eyes, brows, mouth); glasses follow.
- RENDERER_VERSION 1.0.12. Test `test_far_arm_hidden_only_when_it_hangs_behind_the_body`. Fast suite 110 passed,
  slow renders 2 passed. Checked on contact sheets of B1 and B4 frames before and after.

### Fewer wasted attempts (2026-12-11, Claude Duet)
- On 11 December the agency used its 12 daily attempts for 2 good videos. Three were cut off by deploys (two
  "interrupted", one missing file during the image swap); five failed motion QC (re-checked: the same storyboards pass
  with today's code).
- `deploy/ship.sh` now writes `work/data/agency.hold` after the tests pass and waits up to 25 min for a running tick
  (agency.lock) before the swap. A tick that sees a fresh hold (< 2 h) measures and publishes but starts no video.
- `runner.attempts_today()`: videos cut off by a restart or deploy no longer count toward the daily attempt cap.
- A failed QC now names the failed checks in the video's error (render result `qc_failed`).
- Test `test_deploys_dont_cost_attempts`. Fast suite 111 passed.

### Readable scene text (2026-12-11, Claude Duet)
- Judge complaints: headers cut off at the right margin, text hard to read on mobile.
- `text.keep_inside()`: B1 and B4 scene text placed near a side slides inwards (4% margin); a word longer than the
  line shrinks the lettering instead of running off the frame.
- B1 lettering has a thin paper halo, so ink stays readable over painted scenery and drawn lines behind it.
- RENDERER_VERSION 1.0.13. Test `test_scene_text_near_the_edge_stays_in_frame` (B1, B4). Fast 113 passed, slow 2 passed.

### Second acting beat (2026-12-11, Claude Duet)
- Judge complaint: "minimal pose variation". A Short scene of 3 s or more whose lead has no body action in its
  second half now gets `builder.second_beat()`: half way through, the lead moves into a second held pose that fits the
  expression (BEAT_POSES), never the pose it started in.
- Scene runtime: a pose action with `hold` becomes the character's rest pose, so later gestures return to it instead of
  snapping back to the first pose.
- RENDERER_VERSION 1.0.14. Test `test_second_acting_beat_changes_the_held_pose`. Fast 114 passed, slow 2 passed; motion
  QC re-run on 126 retimed B1 and B4 scenes: 0 failures. Checked on B1 and B4 contact sheets.

### AI storyboards survive model slips (2026-12-11, Claude Duet)
- Live, several AI storyboards were thrown away for the plainer rule-based board over small model slips:
  draw_on/text_reveal events aimed at texts the Shorts layout had dropped, a transition named `fade_to_black`,
  a prop `state` given as a string, and boards with no narration segment ids at all.
- `builder.finish()` now prunes events whose target no longer exists (`prune_dangling_events`), sanitize maps unknown
  transitions to the nearest real one (`nearest_transition`), resets a non-dict prop state, drops a `held_by` that names
  no character, and `generate_ai` spreads the narration over the scenes when the model left every scene without ids.
- Drawing is unchanged, so no RENDERER_VERSION bump. Test `test_model_slips_no_longer_throw_away_the_ai_storyboard`
  (reproduces the live ValidationError without the fix). Fast 115 passed, slow 2 passed.

### Opening hook on two lines; B9 labels from the narration (2026-12-11, Claude Duet)
- Judge complaint "doubled text": the Shorts rule pushed every text below y=0.3, so the opening question and its
  answer (laid out at 0.13/0.22) were written over each other on one line, in B1, B4 and B9. Opening titles now keep
  their place (floor 0.1), and `unstack_texts` keeps any two texts on screen together at least 0.07 apart.
- B9 whiteboard (fixed camera): new traits `fixed_camera` and `shorts_text_top` (0.12). The Shorts close-up used to
  cut every second scene's texts at half time, so the result's label vanished half written; B9 now gets no framing.
  Labels above an object no longer get pushed onto it.
- Judge complaint "placeholder labels ('chart', 'laptop')" and "annotations are tiny": rule-layout labels are now a
  number or the strongest word of the narration (`keyword_label`; never a word the narration denies, never the same
  label twice in a pair), and B9 portrait label/note sizes are 54/46 px (were 42/38).
- RENDERER_VERSION 1.0.15. Tests: opening lines (B1, B4, B9), `unstack_texts`, label wording, second label lasts.
  Fast 121 passed, slow 2 passed. Checked on B1/B9 opening frames and B9 phone/kite/sky contact sheets.

### Hook readable on the first frame (2026-12-11, Claude Duet)
- Judge complaint "First frame visual is overly minimalist and fails to hook viewers": a Short's first frame held the
  first pen stroke of the question. `builder.hook_on_first_frame` now shows the opening question whole from frame one
  (B9: kept ink on the board; B1/B4: no write-on); the answer line still writes on, so the opening still moves.
- RENDERER_VERSION 1.0.16. Test `test_hook_question_is_whole_on_the_first_frame` (B1, B4, B9). Fast 124 passed, slow 2
  passed; no QC errors across 7 test scripts x 3 styles with an opening. Checked frame 0 of B1, B4 and B9.

### Script writer: stage-direction check narrowed (2026-12-11, Claude Duet)
- Live, the money video at 19:27 lost three script attempts: `is_stage` flagged ordinary speech (any double quote,
  "shows", "fades", "badge", "icon"), the rewrite kept the word, and each attempt was thrown away.
- The check now flags only screen language ("appears", "cut to", "zoom in", "on screen", "thought bubble", "screen
  shows", a line in brackets). "Research shows", "the feeling fades" and a quoted rule are speech again.
- Agency code only. Test `test_stage_direction_narration_is_detected` extended. Fast 124 passed.

### Daily limits reset on the owner's request (2026-12-11 20:17 UTC, Claude Duet)
- `playbook.LIMITS_RESET_AT`: attempts and good videos made before it don't count toward the 12-attempt / 6-good
  daily caps. The caps themselves are unchanged; publishing still uses the fixed slots. Revert this commit to undo.

### AI storyboards were all failing again: second_beat added a non-action (2026-12-12, Claude Duet)
- Since 70811f3 (12-11 ~19:45 UTC) `second_beat` could pick "determined", which is a pose but not a storyboard action.
  validate() then failed ("animation_events.N.action"), so every AI storyboard fell back to the rule-based template:
  6 of 6 live videos looked the same (owner: "same coin drawing every place ... same template in all shorts").
- second_beat now only uses poses that are also ACTIONS, and `prune_dangling_events` drops any event with an unknown
  action before validate(), so a rule like this can't sink a storyboard again.
- Test `test_second_beat_only_adds_real_actions` (B1, B4, B9; fails without the fix). Fast 127 passed.

### B4 scenes open on different framings (2026-12-12, Claude Duet)
- The judge rejected every survival-rule short since the reset for "near-identical framing": `plan_shots` opened every
  short scene wide at zoom 1.0 and every long scene on the same first shot of the cycle.
- Short scenes now open on wide / medium / close / medium by scene sequence (focused on the lead, head kept clear), and
  long scenes start the shot cycle at an offset per scene. RENDERER_VERSION 1.0.17.
- Test `test_scenes_do_not_all_open_on_the_same_framing` (fails without the change). Fast 128 passed, slow 2 passed.

### Narration: Puck on both voices, Gemini quota day matches Google's (2026-12-12, Claude Duet)
- Owner: "voice will be Puck's voice, from Gemini and also from Kokoro. Gemini TTS first, then Kokoro after the quota
  ends. Gemini quota resets daily 2 PM BST." default_voice was already Puck; the Kokoro fallback used am_michael.
- `kokoro_tts.TWINS`: a Gemini voice with a Kokoro namesake keeps it (Puck -> am_puck, also Fenrir, Kore, Aoede).
- `quota`: Gemini's quota day is midnight Pacific (08:00 UTC now, 2 PM Dhaka; Google's 429 "retry in" agrees), not
  00:00 UTC. Usage is counted by timestamp from the provider's day start.
- After Gemini answers "daily quota exhausted", `check_allowed` refuses Gemini until the reset, so later videos go
  straight to Kokoro instead of spending a failed call each (6 wasted 429s on 12-12 before 05:00 UTC).
- Live free tier for gemini-3.8-flash-tts: 10 requests/day, one per segment, so about one video a day gets Gemini.

### Money drawings: nine new objects, labels name what is drawn, no empty board (2026-12-12, Claude Duet)
- Owner: "same coin drawing every place". The 50 shared props had only a coin and a chart for money, and the rule
  board mapped money, price, cost and pay all to the coin.
- New props (all styles): wallet, credit_card, cash, piggy_bank, receipt, shopping_cart, price_tag, calculator, bank.
  PROP_KEYWORDS split across them (paycheck -> cash, groceries -> cart, price -> tag, swipe -> card, budget ->
  calculator, savings -> piggy bank...). The AI storyboard sees them through the catalog automatically.
- B9 rule board: a first scene with no matching object draws a note card instead of an empty board; the label prefers
  the narration word that chose the drawing (`drawn_word`), never the object's own name, and amounts still come first.
  "looked/feels/seems" are weak words.
- Frames checked (B1, B4, B9 prop sheet; B9 money short). RENDERER_VERSION 1.0.18. Fast 134 passed, slow 2 passed.

### B4 videos never stay in one place (2026-12-12, Claude Duet)
- Live: an AI B4 storyboard put 10 of 10 scenes in one bedroom with one clock, although the notes ask for two to four
  places; the judge rejected every B4 short for "nearly identical backgrounds".
- `builder.vary_places` (after ground_places, AI and rule-based): when a style offers `place_neighbours()` and every
  scene shares one place, later stretches move to neighbouring places (B4 `backgrounds.NEIGHBOURS`: bedroom -> the
  hallway outside it -> the living room). A line that names its own place keeps it. Two places from 4 scenes, three
  from 6. Painting cost: one cold start per batch, a few extra seconds per place, still under the Modal guard.
- Frames checked (procedural). RENDERER_VERSION 1.0.19. Test `test_one_room_videos_move_to_neighbouring_places`.

### B4 figure: a neck, and messy hair as one cap (2026-12-12, Claude Duet)
- Owner: "Stickman figures looking weird". Up close the B4 head floated above the body (the rig's neck segment was never
  drawn) and "messy" hair was four separate spikes that read as horns.
- `character_system.draw` inks chest -> head centre before the head (the head covers the inner part), and messy hair is
  one cap with a ragged fringe that dips toward the side the face looks to.
- Frames checked (bedroom close and kitchen wide). RENDERER_VERSION 1.0.20. Fast 135, slow 2 passed.

- Agency: every niche is now a named, numbered series (Brain Glitches, Rules of the Night, Money on the Whiteboard). The script brief knows the episode number and the one closing line to use, and each upload's description opens with "<series> #N" plus a series hashtag. Rejected and failed videos don't use up a number.

- B4 (survival rules) pictures follow the voice (RV 1.0.21). Judge on "The Pillow Tag Rule": "fails to depict the pillow tag, the eyes or the window reflection" and a figure standing beside the bed while the voice says "you lie frozen".
  - A line that has the lead lying in bed (lie frozen, in bed, asleep, under the covers) lays them down until a line gets them up; B4 staging puts a bed under the body, pillow under the head, and keeps only face actions (no step, turn or full-body pose that would stand them up).
  - A watching eye in a bed scene opens in the blanket, not on the floor. Bed, window and mirror lines get those drawings.
  - Close and medium shots keep a lying lead's face in frame (the head is far from the figure's x).
  - A story that never leaves its room (someone in bed, nobody moves) changes view inside the room (window, doorway, corner: each its own painting) instead of moving to the hallway.
  - Narration verbs match whole words: "white-headed" no longer makes the figure walk, "showers" no longer makes it point, "hid" no longer makes it wave.

- Captions break where a reader pauses (RV 1.0.22). Judge: "text captions split awkwardly mid-sentence". The old greedy split filled each cue to 30 characters and left "...across the" / "pillow seam." and lone words like "rule.". Each sentence is now split into the fewest, most even cues; a cue never ends on a word that leans on the next one (the, your, to, with, two...), prefers breaking at a comma or before a phrase word (across, like, then), and never leaves one word alone.

- Money boards draw the story's own objects (RV 1.0.23). Live "Inflation: The Shrinking Ruler" was built on a ruler, scissors and a money printer, none of which had a drawing, so the board showed price tags and blank notes under labels like "scissors".
  - New drawings: ruler (its "length" state shortens it, ticks and all), scissors, money printer.
  - A line about the same thing shrinking draws it smaller ("smaller ruler"), not "more rulers"; a shrinking ruler is drawn shorter.
  - When a line names something new as well as the last scene's thing, the new thing is drawn (all styles).
  - Long flat drawings are sized by width too, so a ruler no longer runs off the board and across the figure.
  - The note card's lines are thick enough to show (it read as an empty red box).

## 2026-12-12 Judge looks at finished scenes
- The visual judge sampled 12 evenly spaced moments, which caught the whiteboard pen mid-drawing (a head with no body,
  half a prop) and scored pictures viewers only see for a moment. It now takes each scene's finished picture just
  before its cut (from the render's timeline.json); with fewer scenes than frames the longest scenes add middle frames.
  The prompt says so. Test: test_judge_looks_at_each_scene_finished.

## 2026-12-12 Whiteboard figures stand on two legs (RV 1.0.24)
- B9 poses that set no hip angles (talk, think, give, shrug, freeze, determined…) drew both legs on one line, and a
  back arm hanging nearly straight down hid behind the body, so the figure read as a stick with a head. Poses now
  default to a small stance (hips ±5°) and the talk/point/give/lean_in back arm swings far enough back to show.
  Test: test_b9_figures_stand_on_two_legs_and_show_both_arms. Frames checked at full size.

## 2026-12-12 A sticky note is a note, not a red book
- "A yellow sticky note reads $20/hr" drew a red-covered book because "reads" matched the book keyword "read".
  Book keywords are now book/novel/textbook/study; note gains "sticky note" and "post-it". Checked the scene: a
  lined paper note under the ruler. Test: test_a_note_that_reads_is_not_a_book.

## 2026-12-12 Long scenes are split (Shorts)
- The live horoscope Short's AI storyboard put four narration lines in its last scene, so one staging ("Exactly me!",
  same three figures) sat on screen for over ten seconds. finish() now cuts a Shorts scene with 3+ narration lines
  (22+ words) at the line break nearest the middle, repeatedly; the second half keeps the cast and already-shown
  objects, drops the on-screen text and gets its own beat and framing from the layout rules. Pen styles
  (canvas_continuation) are left alone. Scenes are renumbered. Tests: tests/test_scene_split.py. Frames checked.

## 2026-12-12 Whiteboard labels and pen timing (RV 1.0.25)
- Labels: spelled numbers are written as numbers ("eleven inches" -> "11 inches", "twelve-inch" -> "12 inch"); a
  length only labels the ruler; a drawn thing that the line says moves gets "noun verb" ("prices climb") instead of
  the line's longest word ("shortens"). Tests in tests/test_b9.py.
- Pen timing: each beat took the calmest pace that kept it on time, so in a 4-5 s Shorts board the label was still
  being written at the cut or never appeared. pen_schedule now raises a shared floor pace until the scene fits; a
  scene under 8 s that can't fit takes the least overrun, a long one keeps the old per-beat behaviour.
- A wiped board shorter than 7 s keeps its presenter where they stood (canvas.carry presenter_only) instead of
  spending ~2 s redrawing the same figure every other sentence. Frames checked: labels readable before each cut.

## 2026-12-12 Group shots keep everyone in frame
- The live horoscope Short placed three figures at x 0.2 / 0.5 / 0.8 and a 1.4x wide shot (0.71 of the stage) with
  a pan: the outer figures were cut in half at the edges. shorts_layout now runs fit_group on every wide shot (AI or
  rule): it widens the shot (down to 1.0x) and centres it so each figure's centre sits 0.13 inside the frame, keeps
  the ground at the same screen height, and holds the camera still when a move would crop the group. Close-ups are
  untouched. Checked on the live scenes re-rendered locally. Test: test_a_wide_shot_keeps_every_figure_in_frame.

## 2026-12-12 Survival stories react to the voice (RV 1.0.26)

- `builder.atmosphere_beats` (thriller rule profile only) reads each scene's narration:
  shudder/rumble/thud/bang/shaking → `camera_shake`; smash/shatter/crack/break → an fx impact burst
  beside the lead; flicker/lights go out/blackout → `light_flicker` on the first light.
- Beats land at 40% of the scene (clamped), never double one the storyboard already has.
  "breaks the rule", "shakes his head" do not trigger.
- Why: the judge rejected three B4 videos partly for "the room shudders / glass smashes" with nothing on screen.
- Test: `test_the_room_shakes_when_the_voice_says_so`. Frames checked by eye.

## 2026-12-12 Survival stories cut to the object (RV 1.0.27)

- `camera_rules.add_insert`: every multi-shot B4 scene gets one insert (zoom 1.7) on its prop: at the reveal for a
  hidden threat, else a little before the middle; held 1.6 s, then back to the earlier framing. Never on the bed the
  lead lies on or a held prop. Judge asked for "close-ups of key objects".
- `camera_rules.no_half_face`: an insert may leave the lead out but never cuts the face in half at the edge.
- `builder.hang_wall_props`: a window, clock or calendar with no height hangs on the wall at head height instead of
  standing on the floor. Known: over the procedural room background the prop window can overlap the painted one.
- Tests: `test_a_scene_cuts_to_the_object_the_voice_is_about`, `test_a_window_hangs_on_the_wall_and_an_insert_never_halves_a_face`.

## 2026-12-12 Survival leads look scared, and do what the line says (RV 1.0.28)

- `builder.tense_leads` (thriller): a neutral lead becomes worried (afraid when the voice says scared/afraid/scream),
  and talk/point/stand base poses become wary ones (cautious, freeze, crouch, hide, think, step_back), never the same
  twice in a row. Judge: "identical poses".
- `builder.narration_action`: the first verb in the line wins (not the first in the table), and a negated verb is
  skipped or swapped: "do not run" no longer draws a sprint, "do not look at the glass" turns away. All styles.
- `camera_rules.no_half_face` now keeps the lead's whole body (x ± 0.18, head included) fully in or fully out of an
  insert, widening down to zoom 1.3 when needed.
- Tests: `test_a_line_that_says_do_not_run_does_not_draw_a_sprint`, `test_a_horror_lead_looks_worried_and_changes_pose`.

## 2026-12-12 Inserts keep a lying face; stage words draw nothing (RV 1.0.29)

- `keep_head_clear(..., lying=True)`: an insert in a scene whose lead lies in bed keeps their face in frame (a
  headless body on the mattress showed in the pillow-tag rerun).
- PROP_KEYWORDS: ruler no longer matches "inches" ("fingers inches away" drew a ruler on the floor); phone matches
  "texting"/"text message", not "text" ("Text overlay" in a segment's visual note drew a phone).
- Test: `test_an_insert_keeps_a_lying_face_and_stage_words_draw_nothing`.

## 2026-12-12 Whiteboard boards swap sides (RV 1.0.30)

- `b9/rule_layout.draft`: every other board (a fresh canvas and its continuation) mirrors: presenter on the right
  facing left, drawings on the left, the long-format arrow pointing left. User: "completely same template in all shorts".
- Test: `test_every_other_board_swaps_presenter_and_drawing`. Short and long frames checked by eye.

## 2026-12-12 Trend research stays on topic

- `research.on_topic` + per-niche `keywords` in playbook.NICHES: YouTube search for the rules niche returned a GTA
  clip and war news as "hot" titles, and those were fed to idea generation and packaging. Off-topic titles are now
  dropped at scan time and again when inspiration is read (so today's stored scan is filtered too).
- Test: `test_research_keeps_only_titles_on_the_niche`.

## 2026-12-12 Survival-look faces read at phone size (RV 1.0.31)

- B4 eyes are about 40% larger (EYE_W 0.082, EYE_H 0.125 of head radius), set a little wider apart, with a small catch-light each. The mouth and brows are a touch longer.
- B4 gloves are larger (GLOVE_R 0.04 of figure height, was 0.03), so hands read next to the large head.
- Checked side by side on 720 px frames before and after. Test `test_b4_eyes_and_gloves_read_at_phone_size`.

## 2026-12-12 Every B4 cut changes shot size (RV 1.0.32)

- Judge: "near-identical framing". 91 of 151 cuts in the test scripts moved between shot sizes less than 25% apart
  (wide to wide, medium 1.22 to a head-squeezed close). New `camera_rules._separate` (per scene in `plan_shots`, and
  across scenes in the same place via `B4Style.finish_film` -> `vary_film`) reframes the shot beside a weak cut to wide
  or close, whichever separates it from both neighbours; inserts keep their framing. Framings are now wide 1.0, medium
  1.28, close 1.6, insert 1.75. Weak cuts: 15 of 144, all next to an insert that the half-face rule had to widen.
- The 3 s shot cap halves the gap instead of cutting at +2.7 s, which left 0.5 s slivers.
- Test `test_every_b4_cut_changes_shot_size`. Pillow script sheet checked by eye.

## 2026-12-12 Each series has a recurring host

- `playbook.SERIES[*].host`: Brain Glitches stars Juno (B1, ponytail and yellow scarf), Rules of the Night stars Rowan
  (B4), Money on the Whiteboard stars Lena (B9). The factory puts it in the project's `host` setting, the storyboard
  notes name it, and `builder.cast_host` (run on both the AI and rule storyboards in the `ai_storyboard` job) gives the
  lead (the ref in the most scenes, never a threat figure) that look, swapping with any other ref already wearing it.
- Test `test_every_series_has_one_recurring_host`. One frame per style checked by eye.

## 2026-12-12 Long videos, twice a week (RV 1.0.33)

- Plan item 4. `playbook.LONG`: on Wednesdays and Saturdays (UTC) the tick makes one 16:9 long video (asked 420-560 s,
  so 6-8 min lands; at least 650 words) before Shorts, at most 2 attempts a day, none if a good one exists from the last
  2.5 days. It publishes in its own slot (17:00 UTC) and never fills the Shorts queue (`backlog()` counts Shorts only).
  `LONG_RULES` (chapters, re-hooks, 850-1100 words, 50-80 segments) and `LONG_STORYBOARD_RULES` replace the Shorts rules
  for it; packaging drops `#shorts` and allows 70-character titles; the judge is told it is a horizontal video; links
  use watch?v=; niche weights read Shorts only. `python -m agency produce --long` makes one by hand.
- Script generation for long videos may use 7000 output tokens (was 3500, too few for 900 words plus visuals).
- 16:9 frames checked for B1, B4 and B9: B9 long figures (BASE_HEIGHT 580) and drawings (70 units tall) are larger, so
  the board's top is no longer bare; a grown drawing's label follows its real top edge; B1 long figures 540. A large "?"
  kept losing its dot (judged a colour field at drawn size); dots are now judged at scale 1 and drawn solid.
- Tests: `test_long_videos_twice_a_week_in_their_own_slot`, `test_long_whiteboard_drawings_fill_the_board_and_keep_their_dots`.

## 2026-12-12 Explainer Shorts: places, props and acting (RV 1.0.34)

The offline (rule) storyboard for explainer styles stood one neutral figure beside a tiny floor prop in the same room for most scenes.
- **Places:** a line's own place words pick the background (cafe → kitchen, puzzle → classroom, to-do → office, show → room); after two scenes in one place without a cue, the draft moves on through a fixed list of everyday places.
- **Feeling and pose:** the line's words pick an expression (`EXPLAINER_MOODS`), the expression picks a pose, and no scene repeats the last scene's pose (holding a prop aside). Long videos get this too, since they skip the Shorts pose picker.
- **Props:** small props that carry the idea grow toward 46 units on their long side (cap 1.9×); furniture keeps its size. Handheld props are held at chest height (`held_by`, pose `hold`) unless the line says "pick up".
- Looked at: `tools/psych.json` and `tools/pillow.json` sheets on B1. Test: `test_explainer_rule_draft_varies_place_pose_and_shows_props_big`.

## 2026-12-12 Long videos keep the sentence in the captions (RV 1.0.35)

Long (16:9) videos burn captions as Shorts do, but B1 pictures still carried each narration sentence, or a cut-off piece of it ending in "...", as a headline. `finish` now keeps only texts of up to 6 words that are not cut off, for every style except the whiteboard (B9), whose written words are the drawing. Test: `test_long_pictures_never_restate_the_caption`.

## 2026-12-12 Long videos actually get made

Today's two long tries (Saturday) both failed. Four causes, all fixed:
- **Narration:** Gemini's free tier allows 3 voice requests a minute; line 6 of 50 hit it and every later line failed. The narration batch now waits the minute out (the provider's own "retry in Ns", plus 2 s) and asks again; after 30 minutes of waiting in total it narrates the whole video with Kokoro. Tests: `test_per_minute_limit_waits_and_keeps_gemini`, `test_rate_limit_pause_reads_the_providers_hint`.
- **Storyboard:** 50 lines in one answer ran past the model's output budget and the whole video fell back to the rule draft. Long storyboards are now asked for in parts of about 10 lines, each with the story so far; a part that fails becomes a rule draft for its lines only; every part's lead is matched to the first part's ref and look; ids like "7" are matched to "seg_007". Test: `test_long_storyboard_is_asked_in_parts_and_keeps_one_lead`.
- **Script length:** free models wrote 200-470 words for a 650+ word ask, four times running. A short long-form draft is now grown twice by adding lines between the existing ones (kept word for word, renumbered). Test: `test_long_script_is_grown_when_the_model_writes_short`.
- **Daily cap:** the two long tries counted in the Shorts' 24-hour attempts and stopped the day's Shorts. Shorts and long videos now have separate counts; long tries per day 2 → 3. Test: `test_long_tries_dont_use_up_the_shorts_cap`.

## 2026-12-12 Whiteboard words readable on a phone (RV 1.0.36)

The judge turned down today's first long whiteboard video for "small text and labels unreadable on mobile". Long (16:9) sizes were set for a desktop; on a phone held upright a 16:9 picture is about 220 pt tall, so a 38 px label at 1080p came out near 8 pt. B9 long sizes: label 38 → 54, note 34 → 46, headline 56 → 74, number 80 → 100, question 50 → 66, setup 48 → 62, payoff 60 → 78, warning 46 → 60; long captions 40 → 50. Looked at: the long-format sheet.

## 2026-12-12 Night (B4) rule drafts: the clue object reads (RV 1.0.37)

The thriller rule draft left its clue prop at scale 1.0, so a brain was a pink dot by the skirting board. Non-threat props now use the same size rule as explainers (toward 46 units, cap 1.9); a hand-sized thing standing on the floor is capped at 1.4 so it doesn't look giant. Looked at: B4 psych sheet.

### 2026-12-12 — deploy wait, long framing, one-request narration (RV 1.0.38)
- Deploys wait up to 75 min for a running tick (CI timeout 110 min), so a long video isn't cut off by a swap.
- Long videos in B1/B4-type styles without shots: a 1.4x wide shot fitted to every figure and prop, ground at 0.9
  on screen, and a medium cut (1.8x, whole figure) half way through alternate scenes of 5 s and longer.
- Long scripts accept 600 words (650 cost three extra 5-minute tries for a 618-word draft that was used anyway).
- Gemini TTS free tier is 10 requests a day: a Short's lines now go in one request with `<long pause>` between
  them, cut at the pauses (`plan_cuts`); if the cut fails, line by line as before. Long videos stay line by line.
- Third long try (B9, velocity of money) was rejected 3.82 on the pre-1.0.36 renderer: small text, sparse frames.
