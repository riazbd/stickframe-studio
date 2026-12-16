# Unified audiovisual timeline

Built in Phase C on 2026-12-16 (`backend/film/timeline.py`). The schema as built uses integer ticks instead of the
seconds sketched below; see PHASE_C_FILM_TIMELINE.md for the schema, the cut 8 regression and the limits.

Phase A document 6 of 9. Labels as in AUTONOMOUS_FILM_PRODUCTION_ARCHITECTURE.md section 0.

## 1. Current state (forensic)
| Finding | Label | Evidence |
|---|---|---|
| Picture lives in `editor.Timeline` (shots, beats, words, clips, captions, document tracks) | IMPLEMENTED | `editor.py` Timeline |
| Sound lives in a separate dict built by `editor.sound_plan` from the same shot times | PARTIAL | `editor.sound_plan` |
| Word times are estimates, shared by cuts, captions, figure switches and effect timing | PARTIAL | `beats.words_for`, `captions/engine.word_timings` |
| Temporal checks compare picture and sound plans with each other and with word estimates | IMPLEMENTED | `qc.temporal` |
| There is no single file that holds the whole film; the report stores shots, beats and the sound plan separately | PARTIAL | `pipeline.make_film` report |
| Music has no timeline events (one bed for the whole film) | PARTIAL | `sound_plan` music |

## 2. Design: one timeline, many tracks

`timeline.json` is the single source of truth. Every renderer and the mixer read it; nothing else decides a time.

```json
{
  "version": 1,
  "film_id": "...",
  "fps": 30,
  "duration": 62.65,
  "time_source": "forced_alignment",
  "tracks": {
    "narration": [{"id": "n_seg_001", "segment": "seg_001", "start": 0.35, "end": 3.53, "asset": "narr_seg_001",
                   "words": [{"w": "The", "start": 0.35, "end": 0.47}]}],
    "picture": [{"id": "shot_01", "start": 0.0, "end": 3.41, "shot": {"size": "close", "subject": "prop_cursor"},
                 "transition_in": "cut", "assets": ["gfx_screen_01"]}],
    "captions": [{"id": "cap_001", "start": 0.35, "end": 1.6, "text": "The cursor blinks.", "hidden_by": null}],
    "music": [{"id": "mus_01", "start": 0.0, "end": 62.65, "profile": "calm_keys", "section": "bed", "gain_db": -19}],
    "ambience": [{"id": "amb_01", "start": 0.0, "end": 62.65, "asset": "amb_room_night", "gain_db": -33}],
    "foley": [],
    "sfx": [{"id": "sfx_007", "start": 4.12, "asset": "phone_buzz", "anchor": "shot_03:pulse_1"}],
    "markers": [{"t": 21.0, "kind": "turn", "note": "arc turn"}]
  }
}
```

### 2.1 Rules
1. Times come from forced alignment of the real narration. Estimates are allowed only with `time_source: "estimate"`,
   and such a film cannot pass the Voice critic.
2. Every effect has an `anchor` (a shot event or a word); its time is derived, never typed.
3. A J or L cut is a picture edit time different from the audio edit time, both stored.
4. Captions are generated from the narration words and hidden only where a picture shows the same words.
5. The timeline is validated before rendering: no gaps or overlaps on the picture track, every word in a caption,
   every anchored cue inside its anchor's shot.

### 2.2 Migration from today
Phase B builds `timeline.json` from the current `Timeline` and `sound_plan` first (a pure conversion with a test that
renders the same frames as cut 8, compared frame by frame), then moves the renderers to read it. No database change is needed:
the file sits beside `report.json`.
