# Video system forensic audit

Date: 2026-12-15. Branch: `audit/video-reset`. Nothing in this document changes production.

## 0. State of production during the audit

| Control | State | How |
|---|---|---|
| New production | **On hold** | `kv paused = True` in the agency database, the application's own pause (`python -m agency pause` does the same). The runner tick checks it before any new work. |
| Running studio jobs | Cancelled, not deleted | The one open job (painting for v1797325512, "The Pee Math") was cancelled with the app's own job cancel. Its project, script, storyboard and paintings are kept. |
| Publishing | No new uploads | Uploads only happen after a new video passes, and no new video is being made. |
| Already scheduled | **Not touched** | v1797251436 was already scheduled on YouTube before the hold. YouTube may still publish it on its schedule. Cancelling it is an owner decision. |
| Data | Nothing deleted | Videos, scripts, storyboards, paintings, judge records and published records are all kept as evidence. `/prod` and the production database were only read (`?mode=ro`). |
| Deploys | None | This audit is on a branch. `ci-deploy.yml` deploys only on a push to `main`. |

## 1. Method

Evidence comes from five places, all read only:

1. The agency database (`/work/data/agency.db`, read only): all 152 video records, their status, failure reason and judge record.
2. The studio database (`/work/data/stickframe.db`, read only): scripts, storyboards, scenes and narration segments for four videos.
   - v1797320093 "Cursor Blink War", failed the judge at 4.84;
   - v1797314526 "Deadline Mirage", failed at 5.38;
   - v1797266532, passed at 7.52 and published;
   - v1797325512 "The Pee Math", stopped by the hold.
3. The judge's own contact sheets (12 frames, 3 x 4) for those videos, looked at by eye.
4. A fresh test render of every character action in the schema, one action at a time, in a plain room (section 5 and `VIDEO_ACTION_CAPABILITY_MATRIX.md`). Sheets: `docs/audit/actions/actions_0.jpg` to `actions_7.jpg`.
5. The code on `main` at commit 54cdfdc (the deployed code) and every document listed in section 2.

Where a statement rests on fewer than all videos, the sample is named.

## 2. Source-of-truth matrix

What the documents say, what the code does, and what actually runs in production.

| Component | Documentation claim | Actual implementation | Production implementation | Status |
|---|---|---|---|---|
| Product | README, ARCHITECTURE, CLAUDE.md: a local Windows app at 127.0.0.1:8765, never uploads, human approval before packaging | FastAPI app plus an `agency/` package that makes, judges and uploads videos by itself | Linux VPS container `stickframe-web`, agency ticks make and upload with no human review | **Docs wrong** (describe the retired local studio) |
| Styles | README, ARCHITECTURE, CLAUDE.md: two independent packages B1 and B4, never mixed | One package `backend/styles/cartoon` (id `CARTOON`); B1/B4/B9 map to it through `registry.canonical()` | One cartoon style for every video | **Docs wrong**; AGENCY_PLAN is right |
| Style roadmap | STYLE_ROADMAP: 18 styles, each its own package | Marked superseded at the top | Not used | Stale, labelled as such |
| Narration voice | README, ARCHITECTURE: Gemini TTS; model catalog lists Gemini TTS as "exclusive narration provider" | Orpheus (Groq) first, Chatterbox (Kaggle) second; Kokoro and Gemini code still wired as fallbacks | Orpheus, then Chatterbox | **Docs and catalog wrong**; dead fallbacks remain |
| Lip sync | AGENCY_PLAN: "lip sync" as a capability | `backend/audio/lipsync.py`: mouth shapes from **spelling rules**, spread over the narrator's loud stretches | Any character with a `talk` event mouths the **narrator's** voice | **Misleading** (section 4, F12) |
| Scene painter | PAINTER.md: Modal first, then Cloudflare, then hand-built | Kaggle SDXL-Lightning, then Cloudflare FLUX schnell, then Modal, then hand-built | Kaggle and Cloudflare. Modal is skipped: its guard is at $28 and $28.03 has been used | **PAINTER.md wrong**; AGENCY_PLAN right |
| Image-to-video | AGENCY_PLAN track 2, STYLE_ROADMAP "optional later" | **No code** | None | Not implemented |
| Stock footage / sound | AGENCY_PLAN: "Sound effects from Freesound/Pixabay" | Key names exist in the secrets list; no code calls either service | None | Not implemented |
| Character rig | ANIMATION_ENGINE: rigs with IK place a hand exactly on a prop | `rig.py`, `scene_runtime.py` (1456 lines) | Every video | Partly true; see the action matrix |
| Camera and shots | ANIMATION_ENGINE: B4 shot planning, wide/medium/close cycle | Shot planning code exists | **All 82 scenes of the 4 sampled videos are `shot_type: medium`** | Claim not met in production |
| Storyboard | ARCHITECTURE: rule-based builder or AI plus sanitise | AI storyboard (free OpenRouter models) plus `builder.py` (2600 lines) that adds events | AI plus code-added "acting beats" | Code adds 30% of events (F3) |
| Technical QC | ARCHITECTURE: QC result gates the output | `quality/technical.py`: frozen picture, black frames, motion density, loudness, captions | Gates the render | True |
| Frame check | Not documented | `rendering/frame_check.py` repairs layouts and lists faults left | Faults left are **only logged**, never block | Gap (F17) |
| Judge | DUET.md: pass mark 5 or above | `agency/judge.py`: 2 readings, PASS_SCORE 6.5, every key 6.0 or above | Gemini and OpenRouter free vision models on a 12-frame sheet of 270-pixel frames | **DUET.md wrong**; judge cannot see motion, sound or lip sync (F18) |
| Human review | README, ARCHITECTURE: only a human-approved final can be packaged | Review code still exists in the studio | Agency bypasses it and uploads on the judge's pass | **Docs wrong**; no human in the loop |
| Tests | BUILD_STATUS (last updated 2026-12-09): 55 fast tests | 450 fast tests pass | n/a | BUILD_STATUS stale |
| Free only | All docs: `FREE_ONLY_MODE`, never paid | Constant in `backend/config`; eligibility blocks PAID/UNKNOWN | On | True |
| Budget caps | PAINTER: Modal limit $12 / ceiling $28 | `painting/budget.py` reads Modal's bill and refuses over the cap | Modal over its cap, so skipped | True |
| Pause | Not documented in the docs set | `kv paused`, `python -m agency pause|resume`, `agency.hold` for deploys | Used for this hold | True, undocumented |

**Conclusion of the matrix:** the documents a new session reads first (README, ARCHITECTURE, CLAUDE.md, BUILD_STATUS, PAINTER) describe a product that no longer exists. `AGENCY_PLAN.md` and `DUET.md` are closer, and DUET.md has the wrong pass mark. Every decision in the last week was made against a mix of true and false documents.

## 3. What the numbers say

### 3.1 Outcomes (agency database, 152 videos)

| Format | Rejected by judge | Failed | Published | Scheduled | Producing |
|---|---|---|---|---|---|
| Short | 70 | 56 | 6 | 0 | 1 (now cancelled) |
| Long | 2 | 16 | 0 | 1 | 0 |

10 videos have a YouTube id. Failure reasons recorded:

| Reason | Count |
|---|---|
| Interrupted by a server restart (deploys) | 29 |
| Interrupted before script approval | 7 |
| No script passed the story check after 4 attempts | 10 |
| Final render failed QC (mostly motion density) | 8 |
| Invalid model output | 3 |
| Held back by the owner | 3 |

### 3.2 Judge scores (77 judged videos, means)

| Key | Mean | n |
|---|---|---|
| story | **7.55** | 46 |
| clarity | 5.89 | 77 |
| places | 5.88 | 46 |
| match | 5.64 | 77 |
| hook | 4.98 | 77 |
| grounded | 4.66 | 46 |
| variety | 4.51 | 77 |
| overall | 4.51 | 77 |
| people | **4.24** | 46 |

The words that recur in the judge's problem lists (counts over all judged videos): repetitive 50, pose 48, text 47, floating 44, inconsistent 38, narration 30, background 29, stiff 25, floor 23, motion 15, place 15, camera 13, hand 12, expression 11.

**Reading:** the scripts are the strongest part of the system. The painted places are second. The characters (people, grounded, variety, overall) are the weakest, and they are what fails the videos.

## 4. Failure categories

Each row names the evidence. "Sample" means the four storyboards in section 1 (82 scenes, 277 events).

| # | Failure | Evidence | Where it comes from |
|---|---|---|---|
| F1 | **Characters float or sit on air** | Judge problems: "floating" 44, "floor" 23. Action test: `sit` puts the figure in mid-air beside the chair (actions_1). Cursor Blink War sheet: the figure sits on nothing above a laptop on the floor. | `sit` does not target the chair; props with `y: null` drop to the floor line (laptop in scene_001 of v1797320093). |
| F2 | **Stiff, unreadable poses** | Judge "stiff" 25, "pose" 48. Action test: `reach`, `hold`, `push`, `shrug` all show both arms straight out ("zombie arms"). | One generic arms-forward pose family reused for many verbs. |
| F3 | **Gestures with no reason in the story** | 82 of 277 events (30%) in the sample are code-added ("auto: second acting beat", "auto: reaction to an unseen…"). Examples from v1797320093: `cower` on "Cursor keeps blinking, patient, unbothered"; `nod` on "You refuse to glance"; `shake_head` on "notification chimes"; `point` while listening; `talk` plus `step_back` in a silent time jump. | `builder.py` adds acting beats so the motion-density QC passes. The QC rule produced the noise. |
| F4 | **Wrong place from a word** | v1797320093 scene 6: "You rub the bridge of your nose" became background `road/bridge`. Scenes 6 to 14 moved from a desk to a night bridge while the story stays at the desk. | Place choice reads nouns from the line without checking the story's setting. |
| F5 | **Shots the storyboard asks for but the engine cannot draw** | 9 of 82 scene summaries ask for an extreme close-up, a screen, a cursor, a reflection in an eye or a split screen. All 82 scenes are drawn as `medium`. | No close-up, insert or screen shot exists in the cartoon engine. The storyboard model is never told this. |
| F6 | **Screen and small-object actions mapped to body gestures** | "typing", "backspace", "highlight", "delete" became `reach`/`push`. "tilts ear toward laptop" became `turn` + `react` + `point`. | The action vocabulary has no hand-level actions and no screen content. |
| F7 | **No shot variety** | Judge "repetitive" 50, variety mean 4.51. Sample: 82 of 82 scenes `medium`. | Camera planning not used for the cartoon style in production. |
| F8 | **Scene timing does not fit the narration** | v1797314526: scene 7 is 14.9 s with 8 stacked events; scenes 9 to 11 last 1.7 to 2.6 s for long lines and repeat the same "split screen with arrow" summary with no events. | Scene length follows segment boundaries, not story beats; long lines are not split into shots. |
| F9 | **Props do not interact** | Action test: `push` and `pull` leave the box where it is; `fall` passes through the coffee table; `walk_to` ends behind the plant. | No contact, collision or occlusion planning. |
| F10 | **Two-person actions fail** | `embrace`: the lead raises fists in place and never reaches the partner (actions_6). `give` works only because the cup is handed over at arm's length. | No relative positioning between characters. |
| F11 | **Faces too small to carry emotion** | All sampled frames are medium shots of a figure about a third of the frame height in profile; `nod`, `look`, `tremble` show no visible change in still frames (actions_3, 5, 6). | No close-ups (F5, F7); expression changes are a few pixels. |
| F12 | **Lip sync is applied to the wrong person** | `lipsync.py` spreads mouth shapes made from **spelling rules** over the narrator's loud stretches. 15 `talk` events in the sample, 0 characters flagged as speaking; the narration is second person ("You rub…"), so no character is the speaker. | Characters mouth a voice-over. This is not dialogue lip sync. |
| F13 | **On-screen text is noise** | Judge "text" 47. Published v1797266532: a "50" floats over a head with no context; caption fragments. | Text roles are placed without a layout rule. |
| F14 | **Inconsistent scale and proportion** | Judge "inconsistent" 38 ("character proportions relative to the environment"). | Painted places have their own perspective; the rig is placed at fixed floor heights (70% / 82%). |
| F15 | **Painted place and story place disagree** | v1797325512: "bathroom" drawn as template `kitchen`. The painter's own check rejects takes with "something big across the front floor". | Template list is small; the painting prompt and the drawn props are planned separately. |
| F16 | **Story idea fails before production** | 10 videos failed "no script passed the story check after 4 attempts". | Fixed on 2026-12-15 (54cdfdc): the factory now switches idea after two failed attempts. Not yet measured in production because of the hold. |
| F17 | **Faults found are not enforced** | `factory.py` logs "frame check: N fault(s) left" and carries on. Only technical QC blocks. | Gate design. |
| F18 | **The judge cannot see what fails** | It sees 12 still frames, 270 pixels wide. It cannot see motion, timing, sound, lip sync or captions in motion. | Design of `judge.py`. |
| F19 | **The judge passes videos whose defects it names** | v1797266532 passed at 7.52 and was published. Its own problem list: "Characters often appear to be floating", "Some character poses look stiff or unnatural", "inconsistent proportions". Readings also disagree: for v1797320093 one model gave hook 5, the other 7. | A weighted average with a pass mark lets named defects through. One reading when a model is down. |
| F20 | **Deploys kill work in progress** | 29 failures "interrupted by server restart", plus 7 before script approval. | The production box is also the deploy target; a restart drops running jobs. Partly fixed by the carry-on code (a restarted video resumes after script approval). |

### 4.1 Root causes behind the twenty

The twenty failures come from five causes:

1. **The character engine cannot perform most of what the scripts describe** (F1, F2, F6, F9, F10, F11, F12). See the capability matrix: of the 25 actions the brief lists, none is verified, 5 are broken (fall, sit, push, pull, talk) and 3 could not be seen in frames (look, nod, tremble).
2. **The storyboard is written without knowing what the engine can draw**, and code then fills the gap with filler gestures (F3, F4, F5, F6).
3. **There is no shot grammar**: one medium shot per narration segment, no close-ups, no inserts, no cutting on story beats (F5, F7, F8, F11).
4. **The checks reward the wrong thing**: motion density is satisfied by random gestures (F3), the frame check does not block (F17), and the judge is a still-frame average that passes named defects (F18, F19).
5. **The documents were not the source of truth**, so fixes were made against a wrong picture of the system (section 2).

What is **not** a root cause: the scripts (story mean 7.55), the narration voices, the caption engine and the audio mix. The judge rarely names them, and the forensic sample shows the narration placed correctly.

## 5. Contact sheets and frames looked at

| Sheet | What it shows |
|---|---|
| Judge sheet v1797320093 (failed 4.84) | Office at night; figure sits on air over a glowing laptop on the floor; scenes 6 to 14 on a night bridge |
| Judge sheet v1797314526 (failed 5.38) | Kitchen scenes; repeated split-screen frames; long scene with stacked gestures |
| Judge sheet v1797266532 (passed 7.52, published) | Flat figures in odd crouches in a grocery aisle; "50" floating over a head; caption fragments |
| `docs/audit/actions/actions_0.jpg` to `actions_7.jpg` | Every character action, six frames each, in a plain room (`room` template, characters rowan and mara, long format) |

The judge sheets themselves are not committed because this repository is public and those videos were not all published.

## 6. Open points not verified in this audit

- Pixabay and Freesound: keys exist on the VPS but no code uses them. Pixabay's API takes the key as a URL query parameter, which the project's security rules forbid (`CLAUDE.md`: never put secrets in URLs). Not probed.
- Image-to-video on the free GPUs (Kaggle T4): no code, not tested. The owner's earlier trials of Wan, LTX, CogVideoX and SVD showed faces and hands "melting" (STYLE_ROADMAP).
- Whether the idea switch (F16) cuts story-check failures: deployed 09:04 UTC on 2026-12-15, then the hold started.
