# Video implementation roadmap

Date: 2026-12-15. Status: proposal. **No phase after phase 1 starts until the owner approves the strategy.**

Rules for every phase:

- Work on a feature branch; nothing is pushed to `main` until the owner approves the pilot.
- Test in the `stickframe-dev` container, never in `stickframe-web`. `/prod` and the production database are read only.
- `FREE_ONLY_MODE` stays on; no paid or unknown-cost provider; Modal stays skipped while it is over its cap.
- Production stays paused (`kv paused = True`) and no new video is published until the owner says so.
- Nothing is deleted: earlier videos, scripts, storyboards and paintings are evidence.

## Phase 0: hold (done 2026-12-15)

- Production paused with the app's own pause; the open painting job cancelled; nothing deleted.
- Open item for the owner: v1797251436 is still scheduled on YouTube.

## Phase 1: audit and decision (this branch)

- Forensic audit, action matrix, strategy, quality standard, this roadmap.
- **Exit:** the owner chooses a strategy and answers the four decisions in the strategy document.

## Phase 2: documents tell the truth

- Add a "superseded" banner to README, ARCHITECTURE, CLAUDE.md, BUILD_STATUS, PAINTER, STYLE_ROADMAP; fix DUET.md's judge pass mark; describe the VPS agency as it runs.
- Fix the model catalog's stale Gemini TTS entry.
- **Exit:** the source-of-truth matrix in the audit has no "docs wrong" rows.

## Phase 3: shot planner (no rendering yet)

- `beats`: split narration into beats from the word timings.
- Shot menu (strategy section 3) as a schema; the storyboard prompt offers only menu items; unknown shots are dropped with a note.
- Story place recorded once; shots inherit it.
- Tests: the four sampled scripts from the audit produce shot lists with no unrenderable shot, no place jump and lengths within 1.2 to 4 s.
- **Exit:** shot lists for the four audit scripts, reviewed by eye.

## Phase 4: pictures per shot

- Prompt kit per shot type; one palette and light per video; hands-only prompts.
- Picture check extended with the shot's own question, two models, as in the quality standard.
- Code-drawn overlays: screen, clock, notification, kinetic text, two-part comparison.
- **Exit:** one video's worth of shots painted on Kaggle in the dev container, checked, and a contact sheet of every shot looked at by eye.

## Phase 5: editor and render

- Cut on beat boundaries, camera move per shot, variety and repetition rules, captions placed by the subject box.
- Hard checks from the quality standard; faults block instead of being logged.
- **Exit:** a 60 to 90 s pilot from a real script, rendered in the dev container.

## Phase 6: pilot review

- Contact sheet of every shot, the full video watched at normal speed, and an honest written report of what works and what does not.
- The owner reviews it. The pilot is not published.
- **Exit:** owner approval, or a list of changes and back to the phase that owns them.

## Phase 7: calibration

- The owner marks 20 earlier videos; every check is run on them and on the pilot (quality standard section 5).
- **Exit:** every check rejects every owner-rejected video.

## Phase 8: careful relaunch

- Merge to `main` only after the owner approves; deploy with the hold file so no running job is lost.
- Production resumes with publishing still off; the owner watches the first 10 videos.
- Automatic publishing comes back only on the owner's word.

## Separate track: characters (later, optional)

- Choreography templates (`sit_at_desk`, `lie_in_bed`, `stand_at_sink`, `walk_through_door`, `slump_on_sofa`) with fixed furniture, contact points and camera.
- Fix the broken actions the templates need first: `sit` targets the seat, `push`/`pull` move the object, `fall` lands on the floor clear of furniture.
- A moving-picture test per template, checked by eye and by the per-shot vision check.
- Lip sync only for a character with their own dialogue track.
- **Exit:** every template the scripts need is VERIFIED in the action matrix; only then can a `character` shot type join the shot menu.
