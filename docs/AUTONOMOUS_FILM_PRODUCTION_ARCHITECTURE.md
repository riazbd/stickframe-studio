# Autonomous Film Production Intelligence System: architecture and forensic baseline

Phase A document 1 of 9. Written 2026-12-15 on branch `redesign/illustrated-film`. Documentation only: no application
code, infrastructure, database or production setting was changed to write it.

## 0. How to read these documents

Every statement about the current system carries one of these labels and the evidence behind it (file and line on the
branch, a test, a config value or a measured output).

| Label | Meaning |
|---|---|
| IMPLEMENTED | In the code on the branch and exercised by a test or a pilot render |
| PARTIAL | Exists, but covers only part of what the specification asks |
| PLANNED | Designed here; no code yet |
| BROKEN | In the code, and known to give wrong results |
| UNVERIFIED | Claimed somewhere, or likely, but not proven from source, tests or outputs |

Anything not labelled is design for Phase B or later.

## 1. Verified starting state

| Item | Value | Evidence |
|---|---|---|
| Branch | `redesign/illustrated-film`, HEAD `4392126` (docs only) | `git log`; the brief named `9d895a6`, which is one commit older. Nothing else differs. |
| `main` | `54cdfdc`, untouched since the redesign started | `git rev-parse origin/main` |
| Production | paused (`paused` = true in the agency database) | read with `?mode=ro&immutable=1`, DEVELOPMENT_CHECKPOINT.md section 19 |
| Film publishing | blocked: `film_publishing_approved` defaults to False, every film is flagged `not_for_publishing` | `backend/film/job.py` lines 24 to 29 and `render_film`; `agency/factory.py` line 502 |
| Dev box | `/prod` read-only, reduced secrets, firewall to the live app | DEVELOPMENT_CHECKPOINT.md sections 19 to 21 |
| Experimental baseline | cut 8 (`/work/pilot/run8b/film.mp4`) | `run8b/report.json`: 18 shots, 62.65 s, 39 of 40 checks pass, -14.7 LUFS, -2.1 dBTP |
| Known production security gaps | login rate limit, internal authorization | SECURITY_RISK_REGISTER.md; not changed in Phase A by the owner's decision |

## 2. What the current film engine is (one paragraph)

`backend/film` turns a script and its narration into one MP4. Narration clips are placed on a timeline, word times are
estimated from the audio, words are grouped into beats of 1.2 to 4.0 seconds, a text model (or a rule planner) picks one
shot per beat from a fixed menu of ten shot types, paintable shots go to free image models, code shots are drawn per
frame, one procedural music bed, one ambience and per-shot effects are mixed, and named checks decide pass or fail. It
is deterministic for a given plan and seed, it is free to run, and it renders cut 8. It is also built around one world:
a person at a desk with a laptop at night.

## 3. Forensic summary: current capability against the specification

| Spec area | Current state | Label | Evidence |
|---|---|---|---|
| Creative Director, style chosen per story | none; one look is hard-wired | PLANNED | `planner.py` PROMPT (line 24) gives desk, laptop, phone, mug examples; `plan_by_rules` returns "a small home office" (line 115); `paint.py` LIGHT["night"] says "glow of a screen" (line 34); `graphics.Look` has only NIGHT and DAY |
| World building, asset inventory | none; the "place" is one string | PLANNED | `pipeline.make_film` stores `pl["place"]`; no asset records |
| Characters | one code-drawn character in one room | PARTIAL | `figure.py`: fixed hoodie colours (line 27), fixed desk, laptop, lamp and phone (`_room`, line 122), 7 poses |
| Production Designer, method per asset | fixed by shot type, not by asset | PARTIAL | `shots.MENU` kind is "paint" or "code" |
| Painter chain | Kaggle SDXL plus Lightning, then Cloudflare flux schnell, then reuse, then text card | IMPLEMENTED | `paint.Painter.paint`; `kaggle_painter.py` line 48; `cloudflare_painter.py` line 18 |
| Image to video, footage, libraries | none | PLANNED | no code |
| Film Director: shot grammar | ten types, seven camera moves, cuts on words | PARTIAL | `shots.py` MENU, CAMERAS; `beats.shot_bounds` |
| Look at the thing being discussed | only via code shots (screen, phone, clock) | PARTIAL | `planner.py` rule 2 |
| Voice: Orpheus primary, Chatterbox fallback | as coded | IMPLEMENTED | `orpheus_tts.py`, `chatterbox_tts.py`; see VOICE_DIRECTION_AND_TTS_AUDIT.md |
| Voice performance direction | not sent to Orpheus or Chatterbox | PLANNED | `delivery` reaches only Gemini TTS (`gemini_tts.py` line 172), which is switched off |
| TTS word level quality gate | none | PLANNED | `narration.process_segment` checks level, silence, clipping, a loose length ratio (lines 99 to 135) |
| Word timing | syllable weights fitted to speech intervals, not forced alignment | PARTIAL | `captions/engine.word_timings` (line 48) |
| Sound design | one synth music profile, one room ambience, effects tied to code shots | PARTIAL | `editor.sound_plan` (line 222) |
| Audio engineering | ducking, bed balance, loudness, limiter | PARTIAL | `mixer.py`; no EQ, compression or reverb on any bus |
| Unified audiovisual timeline | two structures (shots plus sound plan) built from the same times | PARTIAL | `editor.Timeline`, `editor.sound_plan` |
| Independent critics | hard, temporal and semantic checks; agency judge separate | PARTIAL | `qc.py`; `agency/judge.py` |
| Four topic type test | never run | PLANNED | every pilot used the same night desk script (`/work/pilot/script.json`) |
| Free-only cost control | in place | IMPLEMENTED | FREE_ONLY_MODE, painter quotas, Orpheus daily limits, Modal guard |

The most important finding: the engine is technically sound but creatively single-world. The specification's core
demand (each film gets its own world, look and sound) needs a new layer above the planner, not a tune-up of it.

## 4. Target architecture

### 4.1 Principles

1. One orchestrator process, many logical roles. Roles are functions with typed inputs and outputs, not separate
   services, so the free-only budget is spent once and the state lives in one place.
2. Every role writes a versioned artefact (JSON on disk, indexed in the database). Later roles read artefacts, never
   another role's prompt.
3. Model output is untrusted data. Each artefact has a schema and a sanitizer, as `shots.sanitize` does today.
4. Deterministic rendering stays. Models decide; code draws, mixes and measures.
5. Approval is plural. No single score approves a film (FILM_QUALITY_AND_ACCEPTANCE.md).
6. Free first, bounded always: every external call goes through an adapter with a quota, a cache and a retry budget.

### 4.2 Roles and artefacts

```
script (+ facts)            agency/strategist, unchanged
   |
   v
Creative Director  ------>  creative_brief.json      concept, tone, audience feeling, visual and sonic style family
   |
   v
World Builder  ---------->  world_bible.json         locations, characters, props, palette, rules of the world
                            asset_inventory.json     one record per asset (see CREATIVE_DIRECTOR_AND_WORLD_BUILDING.md)
   |
   v
Production Designer  ---->  production_plan.json     method per asset, cost and quota estimate, fallbacks
   |
   v
Voice Director  --------->  voice_spec.json          voice identity, per-segment performance, semantic chunks
   |                        narration/*.wav + voice_report.json (TTS quality gate)
   v
Film Director  ---------->  shot_list.json           shots, camera, choreography, on the measured word times
   |
   v
Sound Designer  --------->  audio_bible.json, cue_sheet.json
   |
   v
Unified timeline  ------->  timeline.json            one structure for picture, voice, music, ambience, effects, captions
   |
   v
Asset producers           painters, code renderers, character renderer, synth, libraries
   |
   v
Film Editor  ------------>  film.mp4, stems, contact sheet   (current editor and FFmpeg, extended)
   |
   v
Critics  ---------------->  critics_report.json      visual, voice, sound and film critics, plus hard checks
   |
   v
Owner review (until the system has earned trust)  ->  publish queue (unchanged agency path, still gated)
```

### 4.3 Where it lives in the code (design, Phase B)

| New module | Purpose | Builds on |
|---|---|---|
| `backend/film/direction/creative.py` | Creative Director | `content.engine._ask_json` |
| `backend/film/world/` | world bible, asset inventory | `shots.sanitize` patterns |
| `backend/film/production.py` | method choice, quota planning | `painting/budget.py`, `providers` |
| `backend/film/voice/` | voice spec, chunking, quality gate | `orpheus_tts.py`, `chatterbox_tts.py`, `narration.py` |
| `backend/film/sound/` | audio bible, cue sheet | `audio/synth.py`, `audio/mixer.py` |
| `backend/film/timeline.py` | unified timeline | `editor.Timeline`, `editor.sound_plan` |
| `backend/film/critics/` | four critics | `qc.py`, `vision.py`, `agency/judge.py` |

`backend/film/pipeline.make_film` becomes the orchestrator: same entry point, same `render_film` job, same report.

### 4.4 What does not change

The job queue, the database models (any new table needs a documented, backed-up migration), the agency's
publishing gate, FREE_ONLY_MODE, the secrets handling and the deploy path through `main`.

## 5. The nine documents

1. This document: architecture and forensic baseline
2. CREATIVE_DIRECTOR_AND_WORLD_BUILDING.md
3. FILM_DIRECTION_AND_EDITING.md
4. VOICE_DIRECTION_AND_TTS_AUDIT.md
5. SOUND_DESIGN_AND_AUDIO_ENGINEERING.md
6. UNIFIED_AUDIOVISUAL_TIMELINE.md
7. FILM_QUALITY_AND_ACCEPTANCE.md
8. IMPLEMENTATION_ROADMAP.md
9. SECURITY_RISK_REGISTER.md

## 6. Limits of this audit

- No TTS, painter or render was run in Phase A. Findings come from source, tests already in the repo and the pilot
  outputs already on the dev box.
- The installed versions of `chatterbox-tts` and its Hugging Face weights on Kaggle are not pinned and were not
  recorded by any run (UNVERIFIED; see document 4).
- Human listening and viewing are the owner's; this audit can describe what to listen for but cannot replace it.
