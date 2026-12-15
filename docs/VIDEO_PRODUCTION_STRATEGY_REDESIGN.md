# Video production strategy redesign

Date: 2026-12-15. Status: **proposal for the owner's decision. Nothing here is built yet.** Evidence: `VIDEO_SYSTEM_FORENSIC_AUDIT.md` and `VIDEO_ACTION_CAPABILITY_MATRIX.md`.

## Executive recommendation

1. **Why the videos fail.** Not the scripts (judge story mean 7.55) and not the voice. They fail because the puppet characters cannot act out what the scripts say (0 of 25 actions verified, 5 broken), the storyboard asks for shots the engine cannot draw (close-ups, screens, cursors), code fills the gap with random gestures (30% of all events), every scene is the same medium shot, and the checks let named defects through.
2. **Characters leave production for now.** The rig code stays in the repository, frozen, and comes back only when a choreography test proves the actions a script needs (section 6).
3. **Replacement: an illustrated, edited film (strategy D, built from B and C).** Each narration beat gets its own shot: a painted picture from the free Kaggle painter (objects, rooms, point-of-view, hands, places), moved by the camera, plus code-drawn moving parts that must be exact (a blinking cursor, a clock, a phone screen, captions, diagrams). The scripts are mostly second person ("you stare at the cursor"), which suits point-of-view and object shots better than a puppet in the middle of the room.
4. **Keep:** scripts and the story check, Orpheus and Chatterbox narration, captions, audio mix, the Kaggle and Cloudflare painters with their picture check, the job queue, budget guards, pause and hold controls, the uploader. **Retire from production (not delete):** the puppet rig, code-added acting beats, lip sync on the narrator's voice, the still-frame judge as the only gate, stale documents.
5. **How success is measured:** hard defect checks that no score can override, a per-shot vision check at full size, and the owner's own approval of the pilot and the first videos before publishing is switched back on (`VIDEO_QUALITY_STANDARD.md`).

## 1. Strategies considered

| | Strategy | What a video is made of |
|---|---|---|
| A | Character 2D animation (current) | Code-drawn puppets acting in front of painted or drawn rooms |
| B | Cinematic illustrated | One painted picture per shot, camera moves, light and weather effects, cuts on the narration |
| C | Motion design | Code-drawn kinetic type, icons, diagrams, charts and simple shapes |
| D | Hybrid | B for the world and the moments, C for ideas and exact objects, characters only where verified |
| E | Footage | Licensed stock video clips cut to the narration |

## 2. Evaluation

Scores are 1 (poor) to 5 (good), with the evidence for each.

| Criterion | A Characters | B Illustrated | C Motion design | D Hybrid B+C | E Footage |
|---|---|---|---|---|---|
| Quality we can actually produce now | 1: judge people 4.24, grounded 4.66; matrix 0 verified | 3: places is the best visual score (5.88); paintings already pass the picture check daily | 3: captions and text already render cleanly; no diagram library yet | 4: combines the two strongest parts | ?: not tested |
| Fits the scripts (second-person ADHD moments: desk, phone, cursor, clock, bed) | 1: needs hand, screen and contact actions the rig cannot do (F5, F6) | 4: point-of-view and object shots match "you" scripts | 3: good for ideas and numbers, weak for moments | 5 | 3: generic clips rarely match a specific beat |
| Can be verified automatically | 1: needs motion review; stills hide nod, look, tremble | 4: each shot is one picture; a vision check can ask "does this show a laptop with a dark screen?" | 5: deterministic code; exact text | 4 | 2: clip content must be checked frame by frame |
| Repeatable and consistent | 2: deterministic but wrong in the same way | 3: SDXL varies; seeds and a per-video palette help; no faces needed | 5 | 4 | 3 |
| Cost (must be zero) | 5 | 5: Kaggle 30 GPU hours a week; Cloudflare 10,000 free units a day as backup | 5 | 5 | 4: Pixabay is free but its API key goes in the URL, which the security rules forbid; licence review needed |
| Build effort from today | High: every broken action, plus choreography, plus close-ups | Medium: shot planner, painter prompts per shot, camera moves | Medium: a library of animated graphics | Medium to high | Medium plus licence work |
| Risk | Same failures continue | Painted hands and faces can be wrong; text in pictures is unreliable (kept out by the picture check) | Can look generic | Two systems to keep in step | Licence and relevance risk |
| **Total of the five scored rows (of 25)** | **10** | **19** | **21** | **22** | not scored |

C comes close to D because it is easy to verify, but on its own it cannot show the moments the scripts are about (the 2:47 a.m. desk, the full sink, the bed). D keeps C's reliability for everything exact and uses B for the moments.

**Recommendation: D.** E stays as an open option for the owner, after a licence review and a way to call Pixabay without a key in the URL. Image-to-video is not part of the plan: there is no code, the free GPUs are T4s, and the owner's earlier trials showed faces and hands melting. It can be tested later on character-free shots only.

## 3. Storytelling layer

The script stays as it is, including the story check and the idea switch. What changes is what comes after it.

1. **Beats.** Each narration segment is split into beats on sentence and clause boundaries, using the word timings the caption engine already has. A beat is 1.2 to 4 seconds of narration.
2. **Shot menu.** The storyboard model chooses one shot per beat **from a fixed menu of shots the system can make**, not from free text. The model never sees an option it cannot get.

| Shot | Made by | Example beat |
|---|---|---|
| `object_close` | painter | "the cursor keeps blinking" (laptop screen close, screen content drawn in code) |
| `pov` | painter | "you stare at the ceiling at 3 a.m." |
| `hands` | painter, no faces | "you pick up the phone again" |
| `place_wide` | painter | "the kitchen sink is full" |
| `detail_insert` | painter | "the mug of cold coffee" |
| `screen` | code | notification, timer, a text message, a to-do list |
| `clock` | code over painter | "it's 2:47" |
| `diagram` | code | a two-part comparison, a timeline, a simple chart |
| `kinetic_text` | code | the punchline, a key phrase |
| `metaphor` | painter | "your brain has 40 tabs open" (a desk buried in papers) |

3. **One setting per story, written down.** The storyboard records the story's main place once (for example "home office at night"), and every shot inherits it unless the script moves. A word in a line (like "bridge of your nose") can no longer change the place (fixes F4).
4. **No filler.** Nothing is added by code to raise motion. Motion comes from the camera and from the code-drawn parts (F3).

## 4. Visual generation

- **Painter order (unchanged, all free):** Kaggle SDXL-Lightning (2x T4, about 5 s a picture per GPU, up to 24 pictures a batch), then Cloudflare FLUX schnell, then the existing library of earlier paintings, then the hand-built backgrounds. Modal stays skipped while it is over its cap.
- **Prompts per shot type**, with one palette and light setting per video so the shots belong together. Prompts never name people; `hands` shots ask for hands only.
- **Picture check per shot:** the free vision check already in `painting/picture_check.py`, extended with the shot's own question ("Is there a laptop with a dark screen in the middle?") and the existing ones (no people's faces, no writing). A failed picture is repainted once, then replaced by the next fallback.
- **Exact things are drawn in code**, on top of the painting: screen contents, clock faces and times, numbers, notifications, captions. A painting never has to draw text.
- **Volume:** a 60 to 90 second Short at about 2.5 s a shot is 25 to 35 pictures, one Kaggle batch or two. Kaggle's 30 hours a week is far more than the hold-back schedule needs.
- **No paid model, no new provider.**

## 5. Editing engine

- One shot per beat; cuts land on the word boundaries from the narration timings.
- Shot length 1.2 to 4 s; no picture shown twice in a video, except a deliberate callback the storyboard names.
- Camera per shot: slow push, pull, pan or a two-layer parallax; one move per shot; the direction alternates.
- Variety rule: at least four shot types per 30 seconds; never three shots of the same type in a row.
- Sound: the existing mixer; a light SFX hit on cuts that the storyboard marks; music ducks under the voice (already done).
- Captions: the existing engine, placed so they never cover the shot's subject (the shot spec records where the subject is).

## 6. Characters: kept, frozen, with a way back

The rig code stays in `backend/animation` and `backend/rendering`. It is not called by the new pipeline. It can come back when:

1. A **choreography template** exists for each beat type that needs a person: `sit_at_desk` (chair target, hands on the laptop), `lie_in_bed`, `stand_at_sink`, `walk_through_door`, `slump_on_sofa`. A template fixes the furniture, the contact points and the camera, instead of letting the model combine free actions.
2. Each template passes a **moving-picture test** with frames checked by eye and by a full-size vision check: feet or seat on a surface, hands on the object, no overlap with furniture.
3. Lip sync is used only for a character who actually speaks a line of dialogue with their own voice track.

Until then, people appear only as painted hands, backs or silhouettes in B shots, where no identity has to be kept from shot to shot.

## 7. What to keep and what to retire

| Keep (in the new pipeline) | Retire from production (code stays, frozen) |
|---|---|
| Idea finding, scripts, story check, idea switch | Puppet rig and scene runtime for characters |
| Orpheus, then Chatterbox narration | Code-added acting beats in `storyboard/builder.py` |
| Captions engine and word timings | Lip sync on the narrator's voice |
| Audio mixer, synth SFX and music | The AI judge as the deciding gate (kept as an advisory score) |
| Kaggle and Cloudflare painters, picture check, painting cache | Motion-density rule satisfied by gestures |
| Job queue, pause, hold, budget guards, FREE_ONLY_MODE | Kokoro and Gemini voice code paths (the owner ruled both out) |
| YouTube uploader (switched on only after owner approval) | Stale documents: README, ARCHITECTURE, CLAUDE.md, BUILD_STATUS, PAINTER, STYLE_ROADMAP get a "superseded" banner and are rewritten |

## 8. Decisions the owner needs to make

1. Approve strategy D, or choose another.
2. Approve that characters leave production until a choreography test passes.
3. Decide whether the already scheduled video v1797251436 is cancelled in YouTube Studio or left to publish.
4. Decide whether to look at stock footage (E) later; it needs a licence review and a way to call Pixabay without a key in a URL.
