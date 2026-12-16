# Development checkpoint: film engine, pilot cut 8

Written 2026-12-15 (about 19:00 UTC) from the repository, the dev container and read-only reads of the production
database. Every statement below was checked against code or a measured result at that time. Where something is
only planned, the text says so.

The owner accepted **cut 8** as the current experimental pilot baseline on 2026-12-15. No cut 9 is planned yet.

**Updated 2026-12-16 for Phase C (the film timeline): see section 22.** Sections 1 to 21 describe the state on
2026-12-15 and are kept as they were.

---

## 1. Branch and commit

| Item | Value |
| --- | --- |
| Active branch | `redesign/illustrated-film` |
| Latest commit before this document | `71524c9` "Film figure: medium framing keeps the whole back in shot beside the laptop" |
| Cut 8 code | `3a3e9c8` plus `71524c9` |
| Branch point from `main` | `54cdfdc` |
| Commits ahead of `main` | 14 (this document makes 15) |
| Commits behind `main` | 0 |
| `main` | unchanged at `54cdfdc`; it runs in production |

The dev container's clone (`/src` in `stickframe-dev`) is on the same branch and commit.

## 2. Working tree

- **Local clone:** clean before this document; nothing uncommitted.
- **Dev container `/src`:** clean (`git status --porcelain` empty).
- **Scratch files on the dev container:** these are deliberately outside git.
  - `/work/pilot/`: pilot runs, plans and narration copies.
  - `/work/enc.sh`, `/work/rep.py`, `/work/mk8.py`, `/work/mk8b.py`: helper scripts.
  - `/work/enc_cut*.bin|kw`: encrypted review copies.

## 3. Completed redesign work

| Commit | What it did |
| --- | --- |
| `f0e17f5` | Forensic audit of the old puppet renderer and the redesign proposal. Docs only: `docs/VIDEO_SYSTEM_FORENSIC_AUDIT.md`, `docs/VIDEO_PRODUCTION_STRATEGY_REDESIGN.md`, `docs/VIDEO_QUALITY_STANDARD.md`. |
| `c83be02` | Film engine (`backend/film`): beats from narration, a shot menu, a planner, painted and code-drawn shots, an editor and checks. |
| `d2f999b` | The engine joins the studio and the agency behind two switches: `video_engine` and `film_publishing_approved`. |
| `92415dc`, `2409660`, `6d1ea2e`, `cf081fb` | Fixes found in pilot cuts 1 to 4, and `docs/FILM_ENGINE.md`. |
| `c5df0d3`, `9777f00` | First code-drawn character (`figure.py`, 7 poses) and a smaller frame cache. |
| `86174e3` | Vision QC stops asking once two answers are in, and skips a model after two failures in a row. |
| `ba6f8da`, `6e4f31f` | Render memory: x264 `veryfast`, CRF 18, 2 threads, figure cache of 2. Made after cut 7 was killed for memory on the dev box. |
| `3a3e9c8` | Cut 8 changes: the redrawn curved character; the phone shown on the drawn desk seen from above; "medium" and "wide" figure framings; "Okay" on the laptop in the stare pose; new tests. |
| `71524c9` | The medium framing keeps the character's whole back in frame. |

## 4. Video-generation architecture (as implemented)

There are two renderers in the repository.

### The film engine (`backend/film`, this branch only)

It is selected by the setting `video_engine = "film"`, which is the code default in `backend/config/settings.py`.

1. `film/job.py`: the studio job `render_film` reads the project's narration segments and the script's picture notes.
2. `film/pipeline.py`, `make_film()`:
   1. **Beats** (`beats.py`): narration clips are placed and word timings read. Beats are 1.2 to 4 s long, and each cut lands just before its first word.
   2. **Plan** (`planner.py`): a free text model (through `content.engine._ask_json`) picks one shot per beat from `shots.MENU`. It gets up to 3 tries, each told what the last plan broke. With no model, a rule planner is used.
      - The plan is sanitized by `shots.sanitize`.
      - `fixed_plan` lets a hand-written plan replace the model. **All pilot cuts 6 to 8 used hand-written plans.**
   3. **Pictures** (`paint.py`): painted shots go through the free painter chain (section 7). Code shots are drawn per frame.
   4. **Edit** (`editor.py`): camera moves, captions from word timings, the sound plan, and a mix to -14 LUFS. Encoding is 1080×1920 at 30 fps, H.264 yuv420p, AAC 48 kHz.
   5. **Checks** (`qc.py`): hard, temporal and semantic (section 12). The outputs are a `report.json` and a `contact_sheet.jpg`.
3. **Publishing gate:** while `film_publishing_approved` is False (the code default), every film is flagged `not_for_publishing`. The agency (`agency/factory.py`) refuses such a render. Neither switch is in the API's editable settings.

### The old puppet renderer

The old renderer is `backend/rendering`, `backend/animation`, `backend/storyboard` and `backend/styles`. It is still the renderer on `main` and in production.

- On this branch it runs only if `video_engine` is set to `"puppet"`.
- It is kept as evidence, per the audit, and has not been removed.

## 5. Storyboard, visual direction and rendering

- **Shot menu** (`shots.MENU`):

  | Kind | Shot types | Notes |
  | --- | --- | --- |
  | Code-drawn | `screen_doc`, `phone_notify`, `clock`, `kinetic_text`, `compare`, `figure` | |
  | Painted | `place_wide`, `detail_insert`, `pov`, `metaphor` | People are never painted. Person words are stripped from painting subjects. |

- **Visual direction:** a flat-vector editorial style in a navy night palette (`graphics.NIGHT`).
  - The palette: background (14,18,32) to (6,8,14), a warm lamp accent (255,179,71) and cool screen light (120,170,255).
  - A `DAY` palette exists in `graphics.py`, but the character's room is drawn for night only (see section 15).
- **The cut 8 plan** (`/work/pilot/plan8b.json`) has 18 shots: 6 `screen_doc`, 6 `figure`, 2 `phone_notify`, 2 `kinetic_text`, 1 `compare`, 1 `clock`, and **no painted shots**.
- **Rendering:** each frame is a PIL image from the shot's drawer, then the camera box, then captions. Frames are streamed to ffmpeg through `rendering.encoder.FrameEncoder`. The film fades in from black over its first 0.30 s and out over its last 0.90 s; shots cut without transitions.

## 6. Character renderer (`backend/film/figure.py`)

- **Construction:** the character is drawn in code, deterministically, with 2× supersampling. It is a profile view of one seated person facing a desk on the right.
  - Curves are Catmull-Rom splines.
  - One outline covers the head and neck, plus a hoodie torso with a hood.
  - Sleeves are tapered shapes with a round elbow, and the hands are simple shapes.
  - One ink contour is made by eroding the mask.
  - Form shading is a back-edge shadow, a screen and lamp rim on the front, and a window rim on the back.
- **Room:** the moonlit window with a city skyline, a desk, a chair with casters, a lamp, a mug, the phone, and the laptop with its screen facing the viewer.
- **Poses** (`POSES`):

  | Pose | What it shows |
  | --- | --- |
  | `listen` | upright, head turned slightly to the laptop |
  | `sigh` | leaning in, head down, shoulders dropped |
  | `rub_nose` | elbow on the desk, hand at the bridge of the nose, eyes hidden |
  | `ignore_phone` | the phone lit on the desk, the character not looking at it |
  | `stare` | head lowered to the laptop, which shows the word "Okay" |
  | `tired` | slumped, eyes half shut, laptop shut, lamp off |
  | `lean_back` | leaning back, eyes closed, hand in the lap, laptop shut |

- **Framings:**

  | Framing | Zoom | Notes |
  | --- | --- | --- |
  | `full` | 1.2 | |
  | `close` | 1.85 | on the head |
  | `medium` | 1.5 | face and laptop together |
  | `wide` | 1.15 | |

  Only the figure accepts `medium` and `wide` (`shots.FIGURE_FRAMES`).
- **Cues** (visual only, no sound):

  | Cue | Visual |
  | --- | --- |
  | `hum` | sound lines near the laptop |
  | `exhale` | breath lines at the nose |
  | `blink` | a light seam blinking on the shut laptop lid |

- **Second pose:** a shot can cut to `pose2` on the spoken `switch` word. Cut 8 does this once: sigh, then rub_nose on "rub".
- **Not implemented:** walking, talking, lip sync, hand or object animation, and any skeletal rig. Movement is the camera move, the cue, and a pose cut.
- **Memory:** one rendered state is about 30 MB, and the `_render` cache holds 2.
- **Desk from above:** `figure.desk_top()` draws the same desk seen from above. `graphics.draw_phone` uses it when the film has no painted `place_wide` or `detail_insert` to blur behind the phone.

## 7. Asset generation and painting

For the film engine (`film/paint.py`), all providers are free. The order is:

1. **Checked cache:** keyed by `sha256(prompt|seed|size)`.
2. **Kaggle:** a private script kernel with GPU and internet on, Kaggle's default GPU (2×T4). It runs SDXL base 1.0 with the ByteDance **SDXL-Lightning 8-step UNet**, at 8 steps and guidance 0. It makes 2 candidates per shot, with up to 2 rounds.
3. **Cloudflare Workers AI `@cf/black-forest-labs/flux-1-schnell`:** 1024×1024 only, cropped to the frame. Limited by `painter.cloudflare_images_per_day`: 36 in the settings default, and the code falls back to 20 if unset.
4. **Reuse:** a crop of a passing painting of the same room. The object is located by a vision model.
5. **Text card:** the beat's words. This always renders.

Every painting is judged by free vision models (`vision.judge_painting`). A person, writing or an abstract pattern fails it on any model's word.

**Modal is never called by the film engine.**
- The old renderer's painter order still lists Modal after Kaggle and Cloudflare.
- It is capped by `modal_cap_usd_month` (code default 12; production setting 26) and `workspace_ceiling_usd` (28).
- The Modal workspace was measured at about 28.03 USD used earlier on 2026-12-15, so it is effectively closed.

**Pilot usage:**
- Cut 7 had one painted shot, the closing `place_wide`, taken from the cache of an earlier Kaggle SDXL-Lightning run. The phone shots in cut 7 blurred that painting behind the phone.
- Cut 8 has no painted shots, so it made no painter calls (`paint_s` = 0).

## 8. Orpheus TTS (`backend/providers/orpheus_tts.py`)

| Setting | Value |
| --- | --- |
| Provider | Groq free plan, `POST {GROQ_BASE}/audio/speech`, `response_format: wav` |
| Model | `canopylabs/orpheus-v1-english` |
| Voices | male `daniel` (also `troy`, `austin`); female `hannah` (also `diana`, `autumn`). Settings `orpheus_voice_male` / `orpheus_voice_female`. A project's Gemini voice name only decides the gender (Puck is male, so `daniel`). |
| Chunking | at most 200 characters a request; whole sentences are packed into a request up to that limit, and a longer sentence is cut at a comma, semicolon or colon, else at a space; pieces joined with 0.08 s of silence |
| Daily budget kept | 95 requests and 3,400 tokens a day; about 1 token per character, roughly four 150-word Shorts |
| Pacing | 9 requests a minute; rate-limit waits up to 240 s |
| Whole video or none | a video starts on Orpheus only when all its lines fit what is left of today's allowance (`fits()`) |
| Refusals | a terms refusal from Groq holds for an hour |
| Switch | `tts_fallback_orpheus` (default True); needs `GROQ_API_KEY` |

## 9. Kaggle Chatterbox (`backend/providers/chatterbox_tts.py`)

- **Model:** Resemble AI Chatterbox, English, loaded with `ChatterboxTTS.from_pretrained(device="cuda")` from the pip package `chatterbox-tts`. That is the original English model, not Turbo and not the multilingual one.
  - The pip install is **unpinned**; only `torchvision==0.21.0` is pinned. The exact package version is whatever pip resolves on the day of the run, and the kernel does not record it.
- **Generation:** `m.generate(text, audio_prompt_path=<reference>, exaggeration=0.5, cfg_weight=0.5)`. Output is at the model's rate, read back and resampled to 24 kHz mono.
- **Kaggle run:** one private script kernel, slug `stickframe-voice`, with GPU and internet on and no machine shape (default 2×T4).
  - A whole video is voiced in one run. pip install and model load take about 4 minutes, then speech runs at roughly real time.
  - It waits up to 90 minutes for a free GPU place, and up to 50 minutes plus queue time for the run itself. A stuck run is pushed again at most twice.
  - It does not start beside its own stuck run, or while Kaggle's weekly quota is paused.
- **Switch:** `tts_fallback_chatterbox` (default True), and Kaggle must be configured.
- **Cut 8 narration:** all 16 lines of the pilot narration are Chatterbox clips.
  - The production database records them as "ResembleAI/chatterbox (Kaggle T4): follows the Orpheus Puck voice", made 2026-12-15 07:56.
  - They are copied read-only into `/work/pilot/narr/`.

## 10. Voice chunking, conditioning, stitching and post-processing

- **Voice order** (`jobs/handlers.py`, narration job; `segments_service.py`):
  - Gemini TTS is off (`tts_gemini` False). A Gemini request raises "quota exhausted" at once, which hands the video on.
  - The fallback for the whole video is then:
    1. **Orpheus**, if the whole video fits today's allowance;
    2. else **Chatterbox** on Kaggle;
    3. else **Kokoro**, only if `tts_kokoro_last_resort` is True or Chatterbox can't run here at all.
  - If Chatterbox fails, Kokoro is used only under the same condition; otherwise the job stops.
  - One voice per video: locked and imported lines are kept, and every other line is voiced again by the fallback.
- **Chunking:**
  - Orpheus: 200 characters.
  - Chatterbox: 280 characters through the same splitter, with at most 400 pieces a video.
- **Conditioning (Chatterbox):** the reference clip is chosen in this order:
  1. the newest Orpheus clip of the same project voice, at least 4 s long;
  2. else a kept file at `cache/voice_refs/orpheus_<voice>.wav`;
  3. else one fixed line asked of Orpheus now and kept.

  The clip is trimmed to speech, cut to 4 to 9 s, peak-normalised to 0.9, and saved as 16 kHz mono. With no reference, a male voice is not attempted.
- **Stitching:** the pieces of one line are joined with 0.12 s (Chatterbox) or 0.08 s (Orpheus) of silence. There is no crossfade.
- **Post-processing** (`audio/narration.process_segment`), per line:
  1. decode to mono 48 kHz;
  2. trim edge silence at -45 dB, with 0.04 s of padding;
  3. level the active speech to -20 dB RMS;
  4. scale the peak down to 0.89, or soft-clip with tanh above 1.3;
  5. write a WAV.

  It also flags internal silences longer than 1.6 s.
- **Placement:** in the film engine, `beats.place_clips` lays the clips one after another and reads word timings from them.

## 11. Music, ambience, Foley, SFX and mixing

Everything here is original and procedural, from `backend/audio/synth.py`. No sample libraries are used.

- **Music:** `synth.music("tiptoe", ...)`, one fixed profile for every film. It sits at -19 dB, ducks 9 dB under the voice, fades in over 1.5 s and out over 2.5 s.
- **Ambience:** `amb_room_night` at -33 dB for night, dusk and dawn; `amb_room_soft` by day.
- **SFX** (`editor.sound_plan`):
  - typing and clicks from the document track;
  - a lid thud on `lid_close`;
  - a phone buzz on each pulse, plus a chime on the first pulse;
  - clock ticks;
  - a soft whoosh on a cut from a code shot to a painted shot;
  - otherwise the planned `sfx`, but keys, buzzes, ticks and thuds are heard only over the shot that shows them.
- **No Foley for the character:** the `hum`, `exhale` and `blink` cues make no sound.
- **Mixer** (`audio/mixer.render_mix`): narration, music, ambience and SFX buses, with sidechain ducking and holds in short gaps. The bed is balanced against the voice, loudness is measured with ffmpeg EBU R128 and gained to -14 LUFS, and a 5 ms look-ahead limiter sets a -1 dBTP ceiling.
- **Measured on cut 8:** -14.7 LUFS, true peak -2.1 dBTP, voice 22 dB above the bed. Cut 7 measured the same.

## 12. Quality control and video judges

### Film engine checks (`film/qc.py`), all blocking

- **Hard:**
  - shot length 1.0 to 6.0 s;
  - no long still painted shot (a warning only);
  - no three shots of the same type in a row;
  - at least four shot types;
  - neighbouring shots look different (dHash);
  - a painting is used at most once per framing;
  - every beat has exactly one shot, and the shots cover the whole film;
  - every spoken word is in a caption, and captions sit inside the safe area;
  - at most a third of painted shots fall back, and every painting was vision-checked;
  - encoding;
  - loudness -14 ±1 LUFS and true peak at most -1 dBTP;
  - voice at least 10 dB above the bed;
  - no unplanned black picture, and no frozen picture longer than 3.2 s.
- **Temporal:**
  - each cut lands 0 to 0.6 s before its first word;
  - a shot's words end before the next cut;
  - no narration clips overlap;
  - each key, buzz and tick happens over the shot that shows it;
  - captions start within 0.15 s of their first word.
- **Semantic** (`vision.ask`): one frame of each shot, with the words spoken over it, goes to up to 2 free vision models.
  - **Gemini:** `gemini-3.1-flash-lite`, then `gemini-3.5-flash`.
  - **Others:** Groq `qwen/qwen3.8-27b`, then OpenRouter `nvidia/nemotron-3.5-super-vl:free`.
  - A flag from any model fails the shot. A shot no model answered is "unchecked", which is not a pass.
  - A model that fails twice in a row is skipped for the rest of the run.
- **Measured state during the pilots:**
  - `gemini-3.5-flash` answers 429 on this key.
  - The OpenRouter model timed out at 90 s on every frame in cut 6.
  - So cut 8 got **one answer per shot**: 19 answers for 18 shots, mostly Groq qwen.
  - The meaning checks have been lenient. In cut 7 they passed a sunset painting as a dark bedroom, and a stare shot whose laptop was out of frame.
  - **They are not proof of quality**, and every pilot cut was also reviewed frame by frame by eye.

### Agency visual judge (`agency/judge.py`), the production gate

- It runs after the render, on a frame grid of the finished Short.
- **Models:** Gemini `gemini-3.5-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemma-4-31b-it`, then OpenRouter models priced at 0 (checked against `/models` before use).
- It takes 2 readings and averages them. A video passes with an overall score of at least 6.5, and no single score below 6.0.
- If no judge is available, the video is held back.
- It is on `main` and in production. It has **not been run on any film-engine pilot**.

### Old renderer `rendering/frame_check.py`

Layout checks before drawing for the puppet renderer only, such as a person in the air or off the seat.

## 13. Cut 7 and cut 8: where they are

Everything is on the dev container (`stickframe-dev`), under `/work/pilot/`.

| Cut | Run folder | Plan | Seed | Notes |
| --- | --- | --- | --- | --- |
| Cut 7 | `run7/` | `plan7.json` (19 shots) | 4098 | `film.mp4` sha256 starts `6e8a948f5ba0fec9`. |
| Cut 8, first try | `run8/` | `plan8.json` | 4098 | Kept as evidence: the closing was two identical shots, and the checks failed for it. |
| **Cut 8 (baseline)** | `run8b/` | `plan8b.json` (18 shots) | 4098 | `film.mp4` sha256 starts `f196de7af87f2357`. |

- **What each run folder holds:** `film.mp4`, `film_mix.wav`, `report.json`, `contact_sheet.jpg`, `frames/` (one frame per shot) and `paint/` (the painter cache, copied from run 7).
- **Logs:** `run7.log` and `run8b.log`. Cut 7's memory failures are logged in `run7_oom*.log`.
- **Inputs:**
  - `/work/pilot/script.json` holds "Cursor Standoff": 16 lines, 26 beats, 62.6 s.
  - `/work/pilot/narr/` holds the 16 Chatterbox clips copied from the production project `prj_1a278a02f44fa71a4b8`.
  - `/work/pilot/run_fixed.py` is the runner: `python run_fixed.py <run> <plan.json> <seed>`.
- **Review copies:**
  - Encrypted 540-wide copies are at `/work/enc_cut7.*` and `/work/enc_cut8b.*`.
  - The owner's private review page (not published) holds cuts 4, 6, 7 and 8 at 540 wide, the design sheet, the old and new figure, the side-by-side frames and cut 8's contact sheet.
- **Cuts 1 to 6:** `run1` to `run6` on the same box (cut N is runN). `run6b` is a stopped re-check.

## 14. Tests

- **Fast suite:** `pytest tests -m "not slow and not live"` gives **490 passed, 1 skipped, 7 deselected**, with 0 failures, on `71524c9`.
  - `tests/test_film.py` has 41 tests and all pass.
- **Slow film test:** `tests/test_film.py::test_small_film_renders_and_passes_hard_checks` **passed** (run 2026-12-15).
- **Not run for this checkpoint:**
  - the slow puppet renders `tests/test_e2e.py[B1, B4]`, which belong to the old renderer;
  - the 4 live provider tests, which need `STICKFRAME_LIVE=1` and make real API calls.
- **CI:** `.github/workflows/ci-deploy.yml` runs only on pushes to `main`, and it also deploys. Pushes to this branch run no workflow and deploy nothing. So this branch has **no CI run**; the results above are local.
- **Known test failures:** none.

## 15. Remaining visual defects in cut 8 (reviewed by eye at 540×960)

1. **Hands:** simple mitten shapes. The hand at the bridge of the nose reads more like a fist.
2. **Lower body:** mostly hidden behind the desk panel. The legs are never drawn in the seated framings.
3. **Closing wide shot (0:56 to 0:59):** the lower half is dark desk front and the lamp is mostly out of frame. The `wide` zoom (1.15) is barely wider than `full` (1.2).
4. **Lid drop (0:47 to 0:51):** not touched this round. It still shows a blurry orange and grey reflection with a dark head silhouette, which looks softer than the rest of the flat room.
5. **Phone "lights up" (about 0:29):** the shot opens on an unlit black phone screen for about half a second before it lights.
6. **Opening title card:** the semantic check flags its first frames as hard to read while the words appear one by one. It is the single failed check in cut 7 and in cut 8.
7. **Night only:** the figure room always draws the moon and night lighting. A day film with a figure shot would be wrong. This is not handled yet.
8. **Phone backdrop depends on the film:** the phone uses the drawn desk only when the film has no painted `place_wide` or `detail_insert`. A film with a painting would blur that painting behind the phone again, which brings back the clash of rooms.
9. **The model planner doesn't know the new framings:** its prompt doesn't describe the `medium` and `wide` figure framings or the screen word. Cut 8's look depends on the hand-written plan. A model-made plan has not been tested with the new character.

## 16. Known narration and sound problems

These are facts from the code and measurements. The narration has **not** been listening-reviewed in this round.

1. **Delivery speed:** Chatterbox lines come out 15 to 35% shorter than the studio's duration estimate (for example 3.18 s against 4.58 s estimated). Delivery is fast for a quiet night piece.
2. **No breath or room Foley for the character:** a sigh or exhale on screen makes no sound. The fan "hum" is only the room tone bed at -33 dB.
3. **One music profile for every film:** `tiptoe` is a plucky procedural cue, used whatever the mood.
4. **Unpinned Chatterbox install:** the voice could change when the `chatterbox-tts` package changes, and the run doesn't record the version.
5. **Each Chatterbox run reinstalls:** about 4 minutes of setup on every video. It also depends on a free Kaggle GPU place: there were days with runs stuck in the queue (2026-12-13 and 2026-12-14).
6. **Small Orpheus day:** about four Shorts a day, so most videos fall through to Chatterbox.
7. **Hard joins:** line pieces are joined with fixed silences, with no crossfade or breath shaping.
8. **No audio checks beyond levels:** no automated check judges voice quality, pronunciation or sound design. Only loudness, peak, voice-over-bed level and timing are checked.

## 17. Provider restrictions, free-only setup and resource limits

- **Free only:** `FREE_ONLY_MODE = True` is a constant in `config/settings.py` and is enforced in `providers/eligibility.py`. The settings API rejects attempts to change it.
- **Text providers:**
  - order: `nvidia`, `openrouter`, `cloudflare`;
  - OpenRouter: 40 a day, 15 a minute;
  - NVIDIA: 200 a day, 20 a minute;
  - Cloudflare: 8,000 neurons and 100 requests a day;
  - Gemini: 80 a day, 8 a minute.
- **Voices:** Gemini TTS off. Orpheus, Chatterbox and Kokoro switches as in section 10.
- **Painting:** Kaggle and Cloudflare are free; Cloudflare is capped at 36 images a day. Modal is closed in practice (section 7) and never used by the film engine.
- **Never:** raise any spending limit, enable a paid or unknown-cost model, or use Modal for the film.
- **Production state** (read-only reads):
  - `agency.db` holds `paused = true`.
  - The production container `stickframe-web` runs `main`.
  - Neither `video_engine` nor `film_publishing_approved` is stored in production.
  - Production code (`main`) has no film engine.
- **Dev container `stickframe-dev`:**
  - memory 1.2 GB (`memory.max` 1258291200) and 1 CPU (`cpu.max` 100000/100000);
  - runs as user `sf`;
  - a cut 8 render takes about 10 minutes to render plus about 9 minutes of checks, peaking near the memory limit, mostly page cache.
- **Dev isolation:** fixed and verified on 2026-12-15. See section 19.

## 18. Safe next development steps

Each step is for the owner to approve. None has been started.

1. ~~Make `/prod` read-only in the dev container.~~ Done on 2026-12-15 (section 19). One network path to production remains open; see 19.4.
2. **Pin the Chatterbox package version** and record it in each run's result, so the voice can't drift.
3. **Teach the model planner the figure framings and the screen word,** then render a pilot from a *model* plan against the cut 8 baseline.
4. **Character polish** within the current rig: drawn fingers, and a truer wide framing for the closing shot.
5. **Redraw the lid-drop reflection** in the same flat style.
6. **Make the phone always use the drawn desk** (or the drawn room) instead of a blurred painting.
7. **Character Foley:** a soft breath on `exhale`, and a faint fan under `hum`. Also choose the music by mood instead of always `tiptoe`.
8. **Run the agency's visual judge** (`agency/judge.py`) on cut 8 as a second opinion, without publishing.
9. **Only after the owner approves a pilot:**
   1. merge into `main`, which deploys;
   2. watch one agency-made film with publishing still off;
   3. set `film_publishing_approved`;
   4. lift the pause.

   This is the sequence in `docs/FILM_ENGINE.md`.

Production stays paused. Nothing in this checkpoint changes code, data or settings.

## 19. Dev environment isolation (verified 2026-12-15, 19:10–19:25 UTC)

The owner asked for production data to be read-only from the dev box. What was changed, and what was checked afterwards.

### 19.1 Before the change

- Checkpoint `b268735` was on `origin/redesign/illustrated-film`, in the local clone and in dev `/src` (clean). `main` was untouched at `54cdfdc`.
- No pilot, render, test or Kaggle process was running in `stickframe-dev` (only `tini` and `ttyd`).
- Files that live only in the container layer, and would be lost on recreate, were copied to `/work/preserve-20261215/`: `~/.gitconfig`, the render logs `/tmp/r3.txt` to `/tmp/r8b.txt`, `/tmp/patch.py` and `/tmp/tile6.jpg`. `~/.gitconfig` was put back after the restart.
- The host compose file was backed up as `/opt/projects/stickframe/compose.yml.bak-20261215`.

### 19.2 What changed (dev service only)

In `/opt/projects/stickframe/compose.yml`, and the same in this branch's `deploy/compose.yml`:

| | Before | After |
|---|---|---|
| Production work dir | `./work:/prod` (read-write) | `./work:/prod:ro` |
| Secrets | `env_file: ./secrets.env` (all 21 keys) | `env_file: ./secrets-dev.env` (13 keys) |

`secrets-dev.env` sits beside `secrets.env` on the host (mode 600, root). It is `secrets.env` without these 8 keys: `YOUTUBE_OAUTH`, `DRIVE_OAUTH`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `MODAL_TOKEN_ID`, `MODAL_TOKEN_SECRET`, `CLOUDFLARE_GLOBAL_API_KEY`, `CLOUDFLARE_EMAIL`. Why: the YouTube OAuth token can change the live channel, the Drive token writes production backups, Telegram sends messages, Modal spends money, and the Cloudflare Global API Key controls the whole Cloudflare account. The painter and text providers use `CLOUDFLARE_API_TOKEN` first (`text_providers.py`, `auth_mode`), so dropping the global key changes nothing for them. The dev keyring is the null backend, so environment variables are the only source of secrets in the dev box.

The container was recreated with `docker compose up -d --no-deps --no-build --pull never dev`. `stickframe-web` kept the same container id and start time (`2026-12-15T09:04:47Z`), and its `/api/health` answered 200 afterwards. No other container or service was touched.

### 19.3 Verified afterwards

| Check | Result |
|---|---|
| Docker mount table | `/prod rw=false`, `/src/models rw=false`; `/src`, `/work` and `~/.ssh` rw |
| Kernel mount | `/prod` is `ro` in `/proc/mounts` |
| Read `stickframe.db` | 84 tables via `?mode=ro`, from `sqlite3` and from Python |
| Read `agency.db` | Needs `?mode=ro&immutable=1`, because it is in WAL mode and SQLite can't open its lock files on a read-only mount. Read that way, it shows `paused = true`. Plain `?mode=ro` fails with SQLite error 14. |
| `touch`, `mkdir`, Python `open(..., "w")` under `/prod` | all denied: Read-only file system |
| SQLite write to `/prod/data/stickframe.db` | denied: attempt to write a readonly database |
| `/work`, `/src` writable | yes |
| Git in `/src` | `b268735`, clean, identity restored |
| Removed keys absent from the dev environment | yes, all 8 |
| Keys the pilot needs (Groq, Kaggle, Cloudflare token and account id, Gemini, OpenRouter, HF, Pixabay, Freesound, YouTube API key, NVIDIA, Mistral) | present |
| `tests/test_film.py` in the dev box | 41 passed |
| Fast suite in the dev box, one file per process | 491 passed, 0 failed, 3 deselected (56 files) |

Running the whole fast suite as one process in the dev box was killed by the container's 1.2 GB memory cap at about 73% (kernel OOM, about 1.2 GB resident). That is the dev box's existing limit, not the isolation; file by file, everything passes. Run the suite per file in the dev box, or on a bigger machine.

Nothing in the app code reads `/prod`. Only the pilot script copies narration from it, and copying is a read.

### 19.4 What is still open (not changed)

- **No database server.** StickFrame uses SQLite files only. No Postgres or Redis host from other projects on this VPS can be resolved from the dev box, so there are no database network credentials to restrict.
- **The live app's HTTP API:** closed from inside the server on 2026-12-15 by the dev firewall in section 20. The public hostname path is still open, but only as far as the login page (section 20.5).
- **Deploys from `main` would undo the isolation.** `deploy/ship.sh` copies `app/deploy/compose.yml` over the host's `compose.yml` and rebuilds the dev box. `main` still has the old dev service, so a deploy from `main` before this branch is merged would put `/prod` back to read-write and restore all 21 keys. Re-check section 19.3 after any deploy. Merging this branch carries the fix.
- **`~/.ssh` (`devkeys`) stays read-write.** It holds the dev box's git key, which is needed to push.
- **The GitHub `vps.yml` workflow runs as root on the host.** It can still write anywhere, `/opt/projects/stickframe/work` included. It is the operator's channel, not part of the dev box.

### 19.5 To undo

`cp compose.yml.bak-20261215 compose.yml && docker compose up -d --no-deps --no-build dev` in `/opt/projects/stickframe`.

## 20. Dev firewall: the dev box can't reach the live app (2026-12-15, 19:31–19:45 UTC)

The owner approved a narrow, persistent firewall rule. The files are in `deploy/devfw/` on this branch. The live copies are in `/opt/projects/stickframe/devfw/` (root-owned, not mounted into any container) and `/etc/systemd/system/`.

### 20.1 What the server looked like

| Item | Found |
|---|---|
| Docker | 29.0.2, firewall backend `iptables`, using `iptables-nft` 1.8.10 (nf_tables); userland proxy on |
| Host firewall | UFW active (INPUT and FORWARD policy DROP); fail2ban has its own `inet f2b-table`; `DOCKER-USER` was empty |
| Shared network | `riaznur_proxy` (`br-83c315f6f799`, 172.22.0.0/16, gateway 172.22.0.1), IPv6 off |
| Dev box | `stickframe-dev`, 172.22.0.9, no IPv6 address at all (only `lo` in `/proc/net/if_inet6`) |
| Live app | `stickframe-web`, 172.22.0.8, API on TCP 8765, no host ports published; every route of the FastAPI app is under that one port |
| Proxy | `riaznur-caddy-1`, 172.22.0.2, publishes host TCP 80 and 443 (IPv4 and IPv6); admin API is off. `studio.riaznur.com` is behind `basic_auth`; `/term*` goes to the dev box, everything else to `stickframe-web:8765` |
| Bridge filtering | `br_netfilter` is **not** loaded, so traffic between two containers on the same bridge never passes through iptables. A rule in `DOCKER-USER` would not have stopped dev to app at all. |

### 20.2 Paths from the dev box to the live app, before the rule

| Path | Before |
|---|---|
| Direct, 172.22.0.8:8765 or `stickframe-web:8765` | connected; `GET /api/health` with a spoofed `Host` returned 200 |
| Through the proxy's container address, 172.22.0.2:80 and 443 | connected (Host `studio.riaznur.com` got Caddy's 308 to HTTPS) |
| Through the host's published ports, 172.22.0.1:80/443 and the host's public IPv4 address:80/443 | connected (docker-proxy, then Caddy) |
| Public hostname `studio.riaznur.com` (resolves to Cloudflare) | 401 from Caddy's login |
| IPv6 | none: the dev box has no IPv6 address or route |

### 20.3 The rule

The rule lives in the dev box's own nftables tables, separate from the tables Docker and UFW own. It uses `nft` 1.0.9, and Docker's and UFW's tables are not modified.

- `table bridge sf_devfw`, chain `dev_forward` (hook `forward`, bridge priority `filter`, policy accept). It sees frames switched between ports of the shared bridge, without needing `br_netfilter`.
  - dev MAC to app MAC: drop, any protocol;
  - dev IP to app IP: drop (backup by address);
  - dev MAC to proxy MAC, TCP with SYN and not ACK: drop. This stops the dev box opening connections to Caddy, but Caddy's own connections to the dev terminal keep working, because the dev box only answers them with SYN+ACK;
  - dev MAC to proxy MAC, UDP: drop (HTTP/3).
- `table inet sf_devfw`, chain `dev_input` (hook `input`, priority `filter - 10`, policy accept):
  - dev IP to any host address, TCP 80 and 443, new connections: reject with TCP reset;
  - dev IP to UDP 443: drop.

Scope: only packets whose source is the dev box are matched. Public users, Cloudflare, Caddy to app, Caddy to dev terminal, the app's own health loop on 127.0.0.1, other containers, SSH into the host and the dev box's outbound internet (Groq, Kaggle, Cloudflare API, Hugging Face, GitHub over SSH) are not touched.

### 20.4 Persistence

`sf-devfw-apply.sh` reads the current IP and MAC of the three containers with `docker inspect`. It checks their format, then swaps both tables in one `nft -f` transaction, so the old rules are replaced atomically. Three units run it:

| Unit | Covers |
|---|---|
| `sf-devfw.service` (oneshot, enabled, after `docker.service`) | server reboot |
| `sf-devfw-watch.service` (enabled, `Restart=always`) | runs it on every container start, die and network connect or disconnect from `docker events`, so a dev restart, a recreate, a deploy or a new address is covered within a second. If the event stream ends, as on a Docker restart, systemd restarts the watcher after 3 s, and the watcher applies again. |
| `sf-devfw.timer` (enabled, `OnBootSec=30s`, every 1 min, `AccuracySec=1s`) | safety net if the tables are removed by hand or by another tool |

Deploys can't remove it, because `ship.sh` only touches `/opt/projects/stickframe/{app,compose.yml}` and the containers. While the dev box is stopped, the apply step leaves the chains empty, so a stopped dev box leaves nothing to block. On start, the watcher adds the rules within about a second. That second is a small window before the rules return.

### 20.5 Verification (after the rule)

| # | Check | Result |
|---|---|---|
| 1 | Dev to app, direct by IP and by name | timeout (dropped); spoofed `GET /api/health` timed out |
| 2 | Dev to the host's published 80/443, by gateway and by public IPv4 | connection refused (reset) |
| 3 | Dev to the proxy container directly (80, 443) | timeout (dropped) |
| 3 | Dev to the public hostname through Cloudflare | **still answered, with 401 from Caddy's login.** Not firewall-blocked; see below |
| 4 | Public users | from the host through Cloudflare: `studio.riaznur.com` 401 (login page, as before), `/term/` 401, `riaznur.com` 200 |
| 5 | Caddy to app | `wget` from the Caddy container to `stickframe-web:8765/api/health`: 200 |
| 6 | Production health | the app answers 200 on 127.0.0.1:8765. The live container was never restarted (start time `2026-12-15T09:04:47Z` unchanged). |
| 7 | Dev terminal, storage, integrations | Caddy to `stickframe-dev:7681/term/`: 200. `/work` and `/src` writable. `/prod` still read-only, and `stickframe.db` is readable (84 tables). `git ls-remote` over SSH works. Groq, Kaggle, Cloudflare API, Hugging Face and GitHub can be reached. |
| 8 | Persistence | dev restart: rules applied again, still blocked, terminal 200. Dev recreated as a deploy would do it: the watcher applied the rules again within a second, still blocked, `/prod` still `rw=false`. Event stream killed: watcher restarted (`NRestarts=1`). Both tables deleted by hand: the timer restored them at about 2 min 15 s, while the timer still ran every 2 minutes; it now runs every minute to the second. A Docker daemon restart and a server reboot were **not** tested, because both would restart the live app; those are covered by the enabled units. |

The counters reset each time the rules are applied again, which happens every minute and on any container event. Read them right after a probe. Counters after the first probe run: dev to app 16 packets dropped; dev TCP opens to the proxy 13 dropped; dev to host 80/443 4 rejected; the by-address and UDP rules 0. Inspect with `nft list table bridge sf_devfw` and `nft list table inet sf_devfw`; applies are logged in `journalctl -u sf-devfw-watch -u sf-devfw`.

**Remaining exposure, stated plainly:** the dev box can still reach `studio.riaznur.com` through Cloudflare like any internet user. Cloudflare's addresses also serve the Cloudflare API, which the dev box needs, so this path can't be blocked by IP. It stops at Caddy's `basic_auth`. The dev box doesn't hold that password: it isn't in `secrets-dev.env`, and only its hash sits in the Caddyfile, which isn't mounted in the dev box. So production can be changed from the dev box only by someone who has the studio login. Closing even that would need a change to the shared Caddy configuration, for example refusing `studio.riaznur.com` requests whose `CF-Connecting-IP` is this server's own address. That is not done.

### 20.6 To undo

```
systemctl disable --now sf-devfw-watch.service sf-devfw.timer sf-devfw.service
nft delete table bridge sf_devfw; nft delete table inet sf_devfw
rm /etc/systemd/system/sf-devfw*.service /etc/systemd/system/sf-devfw.timer && systemctl daemon-reload
```

## 21. Final read-only security check (2026-12-15, 19:50–20:00 UTC)

The owner decided that the studio login is enough for the public-hostname path. Caddy was not changed, and nothing was restarted. Every check here only reads.

### 21.1 Accepted residual exposure: the public login page

`studio.riaznur.com` is intentionally reachable from the internet, through Cloudflare, like any public site. Anyone, the dev box included, can reach its login prompt. Caddy's `basic_auth` covers the whole site, `/term*` included, before any request reaches the app or the dev terminal. The owner accepted this on 2026-12-15 as normal internet-facing access, not an internal isolation bypass. The page is **not** inaccessible.

### 21.2 Results

| # | Check | Result |
|---|---|---|
| 1 | No studio password, session cookie, auth token or saved browser session in the dev box | **Pass.** No environment variable named like a login. No browser profile, cookie jar, `.har`, `.netrc`, `.git-credentials` or git credential helper. No shell history. No `user:pass@studio` URL or `Authorization: Basic` value in `/home/sf`, `/work` or `/src`. `~/.ssh` holds only the git key, its config and `known_hosts`. Basic auth uses no session cookie, and `ttyd` runs without its own credential. The Caddyfile, which holds only a bcrypt hash, isn't mounted in the dev box. |
| 2 | Requests without the login can't read data or write | **Pass.** Through Cloudflare: `/`, `/api/health`, `/api/projects`, `/api/openapi.json`, `/term/` and a `POST` with `X-StickFrame: 1` all return 401, and so does a wrong password. Sent straight to this server's address with the studio host name, skipping Cloudflare: 401 over HTTPS, and plain HTTP only redirects (308). |
| 3 | Every production API write needs authentication and authorization | **Partly.** From the internet, every write needs the studio login, which is authentication. There is no authorization: it is a single shared user with full access, and the app has no login or roles of its own. Inside the server, the only guard is the network. The dev box is now blocked (section 20), but the other projects' containers on `riaznur_proxy` (`riaznur-web`, `restock-web-1`, `riley-web`, `timeline-staging-web-1`, `timeline-staging-api-1`, `lantern-app-1`) share the bridge with `stickframe-web:8765` and could call it without a login. That is inferred from the network layout. It wasn't tested, so that nothing had to run inside other projects' containers. |
| 4 | Login protections and rate limiting active | **Not met.** The password is stored as a bcrypt hash, and all traffic to the studio host name goes through Cloudflare (`server: cloudflare`). But nothing at the server limits login attempts: Caddy has no rate-limit module, and fail2ban runs only the `sshd` jail. Cloudflare's own rate-limit or WAF settings can't be seen from the server. The server also answers on its own address directly (`DOCKER-USER` is empty, and published ports bypass UFW), so any Cloudflare-only limit can be bypassed. This is about the public site, not the dev box. Closing it needs a Caddy, Cloudflare or host-firewall change, which is the owner's call. |
| 5 | Internal firewall still effective | **Pass.** `sf-devfw-watch` and `sf-devfw.timer` are active, and `sf-devfw.service` is enabled. A new probe from the dev box: app timeout, proxy timeout, host 80/443 refused, outside APIs connected. Counters show the drops. |
| 6 | `/prod` read-only | **Pass.** Docker `RW=false`, the kernel mount is `ro`, and a write fails with `Read-only file system`. |
| 7 | Safeguards preserved | **Pass.** Host compose: dev uses `secrets-dev.env` and `/prod:ro`. The live container is the same, started `2026-12-15T09:04:47Z`, health 200. `agency.db` still has `paused = true`. `main` is still at `54cdfdc`. Nothing was merged, deployed or published. |

### 21.3 Status

- **Dev box isolation:** sufficient for the next architecture phase. The dev box can't write production files, can't reach the live app or its proxy from inside the server, and holds no login. It can reach the public login page like any visitor, which is accepted exposure (21.1).
- **Open production findings, outside the dev box and for the owner to decide:** no login rate limiting at the server (check 4); no authorization or in-app authentication (check 3); and other projects' containers on the shared network can reach the app without a login (check 3). None of these was changed.
- **Owner decision, 2026-12-15 19:56 UTC:** the missing login rate limit (check 4) is kept as a known issue. It does not block the next architecture phase. Nothing was changed for it.

## 22. Phase C: the film timeline (2026-12-16, 06:44 to 07:30 UTC)

Approved by the owner on 2026-12-16 06:44 UTC. Branch `redesign/illustrated-film` only; nothing merged, deployed or
published; production still paused; free resources only; TTS choice and tuning unchanged; no Creative Director work.
Full write-up: `docs/PHASE_C_FILM_TIMELINE.md`.

### 22.1 Branch and commits

| Item | Value |
| --- | --- |
| Branch | `redesign/illustrated-film`, 45 commits ahead of `main` with this document, 0 behind |
| `main` | unchanged at `54cdfdc` |
| Phase C code | `a6bad11` (timeline, renderer and mixer on it, tests), `1708003` and `610df56` (regression runner), `56eba53` (sync figures) |
| Dev container `/src` | pulled to the branch head |

### 22.2 What exists now

- `backend/film/timeline.py`: one timeline with 11 tracks (narration, words, beats, picture, captions, transitions,
  actions, music, ambience, foley, sfx) on integer ticks (48,000 a second; 1,600 a frame), saved as `timeline.json`
  with a checksum, validated and rebuild-checked before every render.
- `editor.render` renders only from the timeline it has just read back; `editor.sound_plan` is a wrapper over it;
  `make_film` adds `report.json["timeline"]` (path, checksum, problems, event counts).

### 22.3 Cut 8 regression

Rendered again through the timeline into `/work/pilot/run8c_timeline` (comparison in its `regression.json`): the MP4 is
**byte for byte identical** to `/work/pilot/run8b/film.mp4` (SHA-256 `f196de7a…40e7b3f`); all 1,880 decoded frames, the
decoded audio, every AAC packet and `film_mix.wav` match; shots, boundaries, beats, words, loudness and duration
(62.65 s) are equal; the 22 picture and sound checks pass as before.

### 22.4 Tests

558 passed, 1 skipped in the fast suite (13 new timeline tests, 2 of them slow, all passing locally; the timeline and
film files pass on the dev container too). A pre-existing clash between the old puppet renderer's slow tests and the
film and painting tests (same result on `bb776ab`) is described in PHASE_C_FILM_TIMELINE.md section 4.1.

### 22.5 Resources

Cut 8 through the timeline: render 557 s, whole run 600 s on 1 CPU; container memory at most 882 MB of 1.2 GB; the
timeline's own work (build, save, load, checks) takes under 0.1 s. Nothing paid was used; no network calls were made by
the regression run.

### 22.6 Limits carried forward

Cut 8's word times are estimates (made before Phase B); the mixer still converts seconds itself (kept for identical
audio; up to one sample early); within-shot animation is still computed by the drawers and checked against the
timeline rather than read from it; Foley cues are silent; music is one bed; voice style is not yet copied into the
timeline; no J or L cuts. Details in PHASE_C_FILM_TIMELINE.md section 5.

### 22.7 Safe next steps (each for the owner to approve; none started)

1. Phase D groundwork on the timeline: let the drawers read actions (typed keys, pulses, pose changes) from the
   timeline instead of computing them, with cut 8 identity as the test.
2. Move the mixer to read sample positions from the timeline (changes 8 of cut 8's 85 effects by one sample; would
   be shown as a measured, deliberate difference).
3. A short test film from Phase B narration, so a timeline with measured word times (`time_source:
   forced_alignment`) is rendered and checked end to end.
4. Then the Creative Director and world-building work (Phase D) writing into this timeline.

