# Film direction, production design and editing

Phase A document 3 of 9. Labels as in AUTONOMOUS_FILM_PRODUCTION_ARCHITECTURE.md section 0.

## 1. Current state (forensic)

### 1.1 Beats and cuts
| Finding | Label | Evidence |
|---|---|---|
| Clips are placed with 0.35 s lead in, 0.32 s gap, 1.2 s tail | IMPLEMENTED | `beats.py` lines 15 to 19, `place_clips` |
| Word times come from `captions.engine.word_timings`: syllable weights fitted to detected speech intervals, not forced alignment | PARTIAL | `captions/engine.py` line 48 |
| Beats split at sentence ends, long ones at the comma nearest the middle, short ones merged (1.2 to 4.0 s) | IMPLEMENTED | `beats.make_beats` |
| A cut lands 0.12 s before its first word | IMPLEMENTED, checked | `beats.shot_bounds`; `qc.temporal` "every cut lands just before its first word" |

Risk: word times are estimates. If a TTS piece speeds up or pauses oddly, a cut or caption can drift. The temporal check
compares the plan with the same estimates, so it cannot catch this. Forced alignment (free, CPU) is the fix (roadmap).

### 1.2 Shot planning
| Finding | Label | Evidence |
|---|---|---|
| Ten shot types: 4 painted (place_wide, detail_insert, pov, metaphor), 6 code (screen_doc, phone_notify, clock, kinetic_text, compare, figure) | IMPLEMENTED | `shots.MENU` |
| Seven camera moves: still, push_in, pull_out, pan_left, pan_right, drift_up, drift_down | IMPLEMENTED | `shots.CAMERAS`; `editor.camera_box` |
| A free text model plans, up to 3 tries, each told the last plan's rule breaks; the plan with fewest problems wins | IMPLEMENTED | `planner.plan` |
| Model output is clamped to the menu; kinetic text may only show spoken words | IMPLEMENTED, keep | `shots.sanitize`, `_words_in` |
| Repairs: variety, close-ups that fit no word, shots over 6 s, erase operations | IMPLEMENTED | `planner.repair_variety`, `repair_details`, `split_long`, `fix_doc_ops` |
| `fixed_plan` for controlled comparisons (cut 8 used one) | IMPLEMENTED | `pipeline.make_film`; `run8b/report.json` planner "fixed plan" |
| No shot sizes beyond full/close (figure also medium, wide); no over-the-shoulder, insert of a hand, two-shot, establishing then reveal | PARTIAL | `shots.FRAMES`, `FIGURE_FRAMES` |
| No choreography: the figure holds a still pose, may switch once on a spoken word | PARTIAL | `figure.state_at`, `_pose_at` |
| Looking at the thing discussed exists only for code shots of screen, phone, clock | PARTIAL | `planner.py` rule 2 |

### 1.3 Production of pictures
| Finding | Label | Evidence |
|---|---|---|
| Painter order: cache, Kaggle SDXL base 1.0 plus SDXL-Lightning 8-step UNet (2 candidates, 2 rounds), Cloudflare flux-1-schnell, reuse a crop of another painting, text card | IMPLEMENTED | `paint.Painter.paint`; `kaggle_painter.py` lines 44 to 96; `cloudflare_painter.py` |
| Every painting is judged by free vision models (subject shown, no person, no writing, not broken, not abstract) | IMPLEMENTED | `vision.judge_painting`, PAINT_KEYS |
| Cloudflare images are 1024x1024 only and are cropped to 9:16 | IMPLEMENTED | `cloudflare_painter.py` docstring, `paint._cover` |
| No image to video, no library images, no footage | PLANNED | no code |
| Method is fixed by shot type, not chosen per asset with a cost estimate | PARTIAL | `shots.MENU` kind |

### 1.4 Editing and render
| Finding | Label | Evidence |
|---|---|---|
| 1080x1920 (short) or 1920x1080, 30 fps, x264 crf 18 veryfast, 2 threads (memory limit) | IMPLEMENTED | `editor.render_video` |
| Painted shots: 1.16 overscan, eased sub-pixel crop moves | IMPLEMENTED | `editor.camera_box`, `draw_painted` |
| Hard cuts only between shots; film-level fade in 0.30 s and fade out 0.90 s | PARTIAL | `editor.py` lines 20 to 21; no dissolves, match cuts or J/L cuts |
| Phrase captions on a dark plate, hidden on kinetic text shots; bottom kept clear of the Shorts interface | IMPLEMENTED | `editor.Captions`; `qc.SAFE_BOTTOM` 0.86 |
| Vignette on every frame | IMPLEMENTED | `graphics.apply_vignette` |
| A contact sheet of every shot with its words | IMPLEMENTED | `pipeline.contact_sheet` |

### 1.5 Known visual limits of cut 8 (owner's list, confirmed against the code where possible)
| Limit | Likely cause in code | Label |
|---|---|---|
| Simplistic hands | `figure._hand` (line 377) draws each hand as one outline with no separate fingers, in two kinds only (on the face, resting) | IMPLEMENTED as is |
| Some composition issues | fixed head and desk positions (`figure.HIP`, `DESK_Y`) for every framing | PARTIAL |
| Orange reflection | not traced to a line yet: `figure._glows` uses the cool screen colour, so the warm accent or lamp colour in `_desk_layer` is the likely source; needs a frame check | UNVERIFIED |
| Opening title readability | the only failed check in cut 8: qwen judged shot_01 kinetic text "not readable", "defect" | BROKEN, measured |

## 2. Film Director (design)

### 2.1 Shot grammar
Extend the menu by data, not by new code paths where possible:

| Field | Values |
|---|---|
| size | extreme_wide, wide, medium, close, extreme_close, insert |
| angle | eye, high, low, top_down, over_shoulder |
| camera | the current seven, plus track_left/right, rack_focus (simulated with blur), handheld_subtle |
| subject | an asset id from the inventory |
| look_at | asset id the character or camera attends to (the thing being talked about) |
| action | a choreography step for the character renderer (reach, turn_head, point, pick_up, put_down, walk_in) |
| transition_in | cut, dissolve, match_cut, smash_cut, whip, j_cut (audio leads), l_cut (audio trails) |

The planner prompt is rebuilt from the world bible and catalogue, so examples come from the film's own world.

### 2.2 Direction rules (checked, not only prompted)
1. The subject of the words on screen at a beat is visible in that beat's shot (look_at present in frame).
2. No more than two shots in a row of the same size and angle.
3. An establishing shot precedes the first close-up in a new location.
4. Screen direction is kept across a cut unless the brief marks a deliberate reversal.
5. Shot length follows the arc's intensity: calm beats allow up to 6 s, hooks and turns 1.0 to 2.5 s.

### 2.3 Choreography
The character renderer gains keyframed actions between poses (interpolated skeleton, as `figure._skeleton` already
computes per pose). Hands get a set of drawn hand shapes (open, point, grip, rest) chosen per action. Phase B starts
with three actions; each one is tested on frames before it is offered to the planner.

## 3. Production Designer (design)

For each asset: candidate methods in order of fit, estimated cost in free quota (Kaggle GPU minutes, Cloudflare
neurons, vision calls), expected quality from past checks, and a fallback. It refuses a plan whose total exceeds the
day's free quota and asks the Creative Director for a cheaper style, rather than spending anything.

## 4. Film Editor (design)
Keep the deterministic renderer and FFmpeg. Add: transitions from the shot list (dissolve and match cut are frame
blends; J and L cuts move only the audio edit), title cards from the brief's style, and per-shot grading from the
palette. The editor reads the unified timeline only (UNIFIED_AUDIOVISUAL_TIMELINE.md).
