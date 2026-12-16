# Phase C plan: one timeline for the whole film (prepared 2026-12-15)

Superseded on 2026-12-16 by the owner's broader Phase C request; what was built and measured is in
PHASE_C_FILM_TIMELINE.md. Steps 1 and 3 to 6 below are covered there; the narration builder from studio segments
(step 1's voice details) is listed there as a limitation.

Branch `redesign/illustrated-film` only. Nothing is merged, deployed or published, and production stays paused.
Free resources only. This phase does not build the Creative Director, World Building or Sound Design work (Phases D
and E); it gives them one place to write into.

## Why this is next

Phase B made narration measurable: each clip has measured word times tied to its SHA-256, a script check, a chosen
voice and a style per video. Today those times still reach the picture and the sound through three separate paths
(`editor.Timeline`, `editor.sound_plan`, caption timings). Every later phase (direction, sound design, critics) needs
one file that says what happens when, so this phase builds it before anything is added on top.

## Steps

1. **Narration track from Phase B.** A builder that reads a project's segments in order and writes the narration track
   of `timeline.json` (UNIFIED_AUDIOVISUAL_TIMELINE.md section 2): each segment's clip, its measured words, its
   narration style and Chatterbox setting (from `voice_selection.plan`), the voice's provenance, and
   `time_source: "forced_alignment"` only when every clip's stored word times match its current SHA-256; otherwise
   `"estimate"` with the segments named.
2. **Pure conversion of today's plan.** Convert the current `Timeline` and `sound_plan` into the picture, captions,
   music, ambience and sfx tracks with no change of any time. Test: cut 8 converted and rendered from the file gives the
   same frames as cut 8 today (frame hashes compared), and the same mixed audio within 1 LSB.
3. **Renderers read only the file.** Move the editor, caption burner and mixer to read `timeline.json`. Each keeps its
   old entry point as a thin wrapper until every caller is moved.
4. **Validation before render** (section 2.1): no picture gaps or overlaps, every narration word inside a caption,
   every anchored cue inside its anchor's shot, every time derived from an anchor or a word, and a failed validation
   stops the render with the reason.
5. **Word-anchored cuts and captions.** Scene cuts and caption changes use the measured word edges (Phase B: 29 ms
   median start error at splices) instead of estimates; a J or L cut stores both edit times.
6. **Report.** `report.json` points to the timeline and its validation result; the temporal checks read the file
   instead of comparing three plans.

## Acceptance

- Cut 8 re-renders from `timeline.json` with identical frames and audio; every existing test passes.
- A test film narrated with Chatterbox calm has `time_source: "forced_alignment"`, every caption word within 60 ms of
  its measured start, and no validation failures.
- A changed clip (new SHA-256) makes the builder fall back to `"estimate"` and name the clip, never use stale times.
- No new paid service, no database migration (the file sits beside `report.json`), memory within the dev box's 1.2 GB.

## Tests to add

Builder from fixture segments; round trip of cut 8's plan; validation cases (gap, overlap, uncaptioned word, cue
outside its shot, stale word times); renderer reads only the file (a changed file changes the frame, a changed legacy
plan does not).

## Out of scope

Creative brief, world bible, asset inventory, shot grammar, choreography, audio bible, Foley, music profiles, critics,
any publishing switch, the security items in SECURITY_RISK_REGISTER.md, and production restart.

## Risks

- Frame-identical re-rendering may expose hidden randomness in the current renderer; each source of it is pinned or
  seeded and recorded rather than tolerated.
- Kaggle GPU quota is weekly and now also voices every video; test renders reuse stored narration instead of new runs.
