# Phase C: the film timeline

Branch `redesign/illustrated-film` only. Started 2026-12-16 on the owner's approval. Nothing is merged, deployed or
published; production stays paused; free resources only. The Creative Director, World Building and Sound Design work
(Phases D and E) is not started here. TTS model choice and tuning are unchanged (Chatterbox calm first, Orpheus as the
fallback, from `audio/voice_selection.py`).

## 1. What changed

Before this phase a film's timing lived in three places: `editor.Timeline` (shots, beats, words, captions, document
tracks), `editor.sound_plan` (a separate dict of sounds rebuilt from the shot times) and the caption engine's cues. The
renderer chose a frame's shot, caption and fade by comparing float times frame by frame.

Now there is one record, `backend/film/timeline.py`, saved as `timeline.json` beside every film:

```
make_film ─ place_clips, words_for, make_beats, plan, shot_bounds, paint, editor.prepare
          └ timeline.build(view)  ──► FilmTimeline (integer ticks, 11 tracks)
                                      │ save: timeline.json (atomic write, SHA-256 checksum)
editor.render ◄─ load(timeline.json) ─┘ validate() and rebuild_differences() must both be empty
   ├ render_video(view(ft), ft)   shot, caption and fade per frame from the timeline's frame ranges
   ├ mix_plan(ft) ─► mixer.render_mix
   └ mux(duration = ft.duration)
```

- **One timing system.** `editor.sound_plan` is now a thin wrapper over `timeline.mix_plan(timeline.build(...))`, and
  `editor.render` renders only from the copy of the timeline it has just read back from disk, so the saved file is
  exactly what was rendered. `editor.Timeline` remains as the working view the drawers use; it is rebuilt from the
  timeline (`timeline.view`).
- **Exact time base.** Every time is a whole number of ticks. One tick is one audio sample at 48 kHz (the mixer's
  rate), so one frame at 30 fps is exactly 1,600 ticks. Frame `i` starts at `i × 1600`; nothing is added up in floating
  point, so nothing drifts. A tick converts back to seconds as `ticks / 48000`, which returns bit for bit the float the
  old code used for any time stored in whole milliseconds (every film time is: words, beats, shots and sounds are all
  rounded to 3 decimals before they reach the timeline).
- **Discrete choices are stored, not recomputed.** Which shot each frame shows, which caption is on screen and which
  frames fade are fixed when the timeline is built (using exactly the rules cut 8 used) and stored as frame ranges.
  Continuous values inside a shot (camera progress, easing, blink phase) still come from the frame time `i / 30`, as
  before.
- **Anchors.** Every sound effect names the shot or action that makes it (a typed key, a phone pulse, a clock change,
  the laptop lid, the cut into a painted shot). Every word names its narration clip. Validation checks the anchors.
- **Checks before rendering.** `validate()` refuses gaps or overlaps between shots, frames with no shot, a word in no
  caption or in two, a caption that does not cover its words, two captions on one frame, overlapping narration clips,
  a word outside its clip, a sound outside its shot, an action outside its shot, and any time outside the film.
  `rebuild_differences()` rebuilds the drawers' view from the file, builds a timeline from that view again and compares
  event for event, so a drawer whose behaviour drifted from the file is caught before a frame is drawn.
- **Files touched.** `film/timeline.py` (new), `film/editor.py` (render, render_video, sound_plan, Captions.draw_cue),
  `film/pipeline.py` (builds the timeline, passes it to the render, adds `report.json["timeline"]`), `film/beats.py`
  (each word records whether its time was measured or estimated), `film/job.py` (passes the narration's source to the
  timeline). Nothing else in the renderer, the drawers, the mixer, the TTS pipeline or the security code changed.

## 2. Schema (`stickframe.film-timeline`, version 1)

```json
{
 "schema": "stickframe.film-timeline", "version": 1,
 "time_base": {"ticks_per_second": 48000, "fps": 30, "ticks_per_frame": 1600, "audio_sample_rate": 48000},
 "film": {"title": "...", "format": "short", "width": 1080, "height": 1920, "time_of_day": "night",
          "duration": 3007200, "frames": 1879, "seed": 4098, "time_source": "estimate | mixed | forced_alignment"},
 "mix": {"target_lufs": -14.0, "true_peak_db": -1.0, "buses": ["narration", "music", "ambience", "sfx"], ...},
 "provenance": {"builder": "film.timeline.build", "schema_version": 1},
 "tracks": {
  "narration":   [{"id": "narr_seg_001", "start": 16800, "end": 162768,
                   "data": {"segment_id", "text", "asset", "asset_sha256", "gain_db", "voice"}}],
  "words":       [{"id": "w0001", "start": 18720, "end": 30960, "anchor": {"track": "narration", "id": "narr_seg_001"},
                   "data": {"text", "segment_id", "timing": "measured | audio | estimate"}}],
  "beats":       [{"id": "b01", "start", "end", "data": {"segment_id", "text", "words": ["w0001", ...]}}],
  "picture":     [{"id": "shot_01", "start", "end",
                   "data": {"shot": {every Shot field but start/end}, "kind", "camera", "effect",
                            "first_frame", "last_frame", "captions": "shown | hidden", "transition_in": "fade_from_black | cut"}}],
  "captions":    [{"id": "cap_001", "start", "end",
                   "data": {"text", "words": ["w0001", "w0002"], "first_frame", "last_frame", "frames", "style"}}],
  "transitions": [{"id": "fade_in" | "fade_out", "start", "end", "data": {"kind", "curve", "first_frame", "last_frame"}}],
  "actions":     [{"id": "shot_04_pulse0", "start", "anchor": {"track": "picture", "id": "shot_04"},
                   "data": {"kind": "document | lid_shut | phone_pulse | clock_change | pose | character_cue", ...}}],
  "music":       [{"id": "music_bed", "start": 0, "end", "data": {"profile", "seed", "volume_db", "duck_db",
                   "fade_in", "fade_out", "automation": [...]}}],
  "ambience":    [{"id": "amb_room", "start": 0, "end", "data": {"asset", "volume_db", "fade_in", "fade_out", "duck"}}],
  "foley":       [{"id": "foley_shot_09", "start", "anchor": {"track": "actions", "id": "shot_09_cue"},
                   "data": {"cue": "exhale", "asset": null}}],
  "sfx":         [{"id": "sfx_001", "start", "anchor": {"track": "picture | actions", "id": "...", "kind": "..."},
                   "data": {"asset", "volume_db", "duration"}}]
 },
 "checksum": "sha256:<hex of the canonical JSON of everything above>"
}
```

All `start`, `end`, `duration`, `fade_in`, `fade_out` and automation `at` values are integer ticks. Events of any
track may overlap (effects over narration, two effects at once). `save()` writes to a temporary file, flushes and
renames, so a crash leaves the previous file or the new one, never half of one; `load()` refuses a wrong schema,
version or time base, a checksum mismatch and any non-integer time.

## 3. Cut 8 regression (measured 2026-12-16, 06:59 to 07:09 UTC, dev container)

Runner: `bench/film/cut8_regression.py /work/pilot run8b plan8b.json 4098 run8c_timeline`. It calls `make_film` with
cut 8's fixed plan and seed, so the whole new path runs: build, save `timeline.json`, reload with checksum, validate,
rebuild check, render from the reloaded copy, mix, mux, then the film checks. Inputs: the same 16 narration files and the
141 words cut 8 used (taken from its report; today's word timing gives the same 141 words and times for this audio, which
the runner also checked). Painting and the vision check were off: cut 8 has no painted shots, and the vision check reads
the finished frames and does not change them.

| Compared with `/work/pilot/run8b` | Baseline (cut 8) | Through the timeline | Same |
| --- | --- | --- | --- |
| `film.mp4` SHA-256 | `f196de7a…40e7b3f` | `f196de7a…40e7b3f` | **yes, byte for byte** |
| Decoded video frames (ffmpeg framemd5) | 1,880 | 1,880 | **all 1,880 identical** |
| Decoded audio (PCM MD5) | `d5ae01de…e1a8` | `d5ae01de…e1a8` | **yes** |
| AAC packets (framemd5) | 2,937 | 2,937 | **all identical** |
| `film_mix.wav` SHA-256 | `da001f56…011a7d` | `da001f56…011a7d` | **yes** |
| Duration | 62.65 s; video 62.667 s, audio 62.650 s | the same; timeline 3,007,200 ticks = 62.65 s, 1,880 frames | yes |
| Shots, scene boundaries, picture settings | 18 shots | 18 shots, every field equal | yes |
| Beats and words | 26 beats, 141 words | equal | yes |
| Loudness | −14.7 LUFS, −2.1 dBTP, voice 22.0 dB over the bed | the same | yes |
| Picture and sound checks (`qc.hard`, `qc.temporal`) | 22 of 22 passed | 22 of 22 passed | yes |

Because the MP4 itself is byte-identical, there is no container metadata difference to explain either. Cut 8's 18
vision-model checks (one failed on 2026-12-15: a model could not read shot 1's words) were not repeated; they read the
frames, which are identical.

Cut 8's timeline: 129.7 KB; 16 narration clips, 141 words, 26 beats, 18 shots, 42 captions, 2 fades, 136 actions,
1 music bed, 1 ambience bed, 4 (silent) Foley cues and 85 sound effects. `validate()` and `rebuild_differences()` are
both empty.

### 3.1 Cost (cut 8, dev container: 1 CPU, 1.2 GB)

| | Cut 8 on 2026-12-15 | Through the timeline |
| --- | --- | --- |
| Render (frames, mix, mux) | 602.5 s | 556.9 s (same work; the box was quieter) |
| Whole run | 1,119.9 s (with 19 vision checks) | 600.1 s (no vision checks) |
| Peak memory | not measured | 619 MB in the Python process; container at most 882 MB of 1,200 MB (sampled each second) |
| CPU | not measured | 416 s Python, 243 s ffmpeg |
| Timeline work | none | load and checksum 6 ms, validate 1 ms, build 34 ms, rebuild check 30 ms, write 16 ms |

The timeline adds well under a second to a ten-minute render and no measurable memory.

## 4. Synchronization (tests in `tests/test_film_timeline.py`)

| Test | Result |
| --- | --- |
| Every 7th millisecond of an hour converts to ticks and back to the identical float | pass |
| Every frame of an hour: `frame_start(i) / 48000 == i / 30`, and the frame of a tick is exact | pass |
| Adding 1/30 a hundred thousand times drifts; frame 108,000 is exactly 3,600 s in ticks | pass |
| Each cut is on the first frame at or after the shot start, 120 ms before the shot's first word | pass |
| Every word is in exactly one caption; each caption starts on its first word and ends after its last | pass |
| A caption shows at most 160 ms after its first word starts (the caption before holds 100 ms, unchanged) | pass |
| Each phone buzz, chime, clock tick and lid thud is within 0.5 ms of its action; the action's frame is within one frame | pass |
| The mixer places each effect on the timeline's sample or one sample earlier (its `int()` truncation, kept for cut 8) | pass |
| Effects over narration and two effects at once are valid, and both are heard in the mix | pass |
| `mix_plan` equals the old `sound_plan` exactly (fixture with every shot type that makes sound) | pass |
| A small film rendered through the timeline matches the old renderer: same frame MD5s, same mix WAV bytes | pass |
| Save, reload, checksum, damaged file, cut-off file, float time and a crash during save | pass |

Measured on cut 8's saved timeline (`bench/film/timeline_stats.py`):

- **Cuts:** every one of the 17 cuts lands 89 to 120 ms before the first word of its shot (120 ms is the rule; a cut
  waits for the next whole frame).
- **Captions:** 16 of 42 captions appear on or up to 37 ms before their first word; 26 appear after it, at most 132 ms
  (the 100 ms hold of the caption before, plus frame rounding). Unchanged from cut 8.
- **Sounds and actions:** the 9 effects tied to an action (phone buzzes and chime, clock ticks, the lid) are within
  0.5 ms of it, and each action's first frame is within one frame (33 ms) of its sound.
- **Samples:** 77 of 85 effects start on exactly the timeline's sample; 8 start one sample (0.02 ms) earlier because the
  mixer truncates. All 16 narration clips start on exactly the timeline's sample.

### 4.1 Test runs

- **Local, fast suite** (`pytest tests -m "not slow and not live"`): 558 passed, 1 skipped, 0 failed (547 before this
  phase, plus 11 new fast timeline tests).
- **Local, slow film tests:** both pass, including the new render comparison against the frozen old renderer
  (`tests/film_legacy.py`, copied from commit `bb776ab`).
- **Dev container:** `tests/test_film_timeline.py` and `tests/test_film.py`, slow tests included: 53 passed.
- **Known clash, not caused by this phase:** running the old puppet renderer's slow tests (`tests/test_e2e.py`) in the
  same session as the film and painting tests makes 2 film tests fail and 6 painting tests error, because the puppet
  test switches `video_engine` to `puppet` in the shared test database and reuses a script that then fails the
  originality check. The same 2 failures and 6 errors happen on `bb776ab`, before any Phase C code. Each file passes on
  its own. Left as it is, since it belongs to the retired renderer's tests.
- **No CI:** pushes to this branch run no workflow (CI runs, and deploys, only on `main`).

## 5. Remaining limitations

1. **Cut 8's word times are estimates.** Its narration was made before Phase B measured word times, so its timeline
   says `time_source: "estimate"` (words timed from the detected speech). A film made from Phase B narration gets
   measured times and says so word by word.
2. **The mixer still converts seconds to samples itself.** It truncates effect times (`int(at × 48000)`), rounds
   narration starts and truncates ambience starts. For whole-millisecond times this lands on the timeline's sample or
   one sample (0.02 ms) early. It is kept so cut 8's audio stays byte for byte the same; moving the mixer to read ticks
   directly is a one-line change per bus for a later phase, which would change some sounds by one sample.
3. **Within-shot animation is still drawn by the drawers.** Typed keys, phone pulses, clock changes and pose switches
   are recorded as actions in the timeline for inspection and sound, and `rebuild_differences()` proves the drawers
   still agree with them, but the drawers compute them again rather than reading them. Making the drawers read the
   actions is part of the direction work in Phase D.
4. **Caption hand-over.** A caption can appear up to up to 132 ms after its first word on cut 8 (measured), because the
   previous caption holds 100 ms after its last word. This is cut 8's behaviour, kept on purpose.
5. **Foley is a placeholder.** The figure's hum, exhale and blink cues are on the foley track with no sound, as in cut 8.
6. **Music is one bed.** Its automation (fades, ducking, level) is recorded, but there are no music sections or cues
   yet (Phase E).
7. **Voice provenance in the timeline is thin for studio projects.** The narration events record the clip's file and
   SHA-256, and the source engine for studio films; the style and Chatterbox setting are in the segment's stored
   provenance, not copied into the timeline yet.
8. **No J or L cuts.** Picture and sound cut together; the schema allows separate times, nothing writes them yet.
