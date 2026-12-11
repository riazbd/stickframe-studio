# Animation engine

The engine is deterministic. The same scene JSON, style version and frame index always produce the same pixels. That is what makes checkpoints, the studio preview and the final render agree.

```
Scene JSON ──► SceneRuntime (state at time t) ──► style drawing (B1 or B4) ──► compositor ──► FFmpeg
                  ▲                                                       │
        timeline (narration timing)                         captions, transitions, camera
```

## Scene model (`backend/storyboard/schema.py`)

A scene is validated by `SceneSpec` and contains:

- `scene_id`, `sequence`, `duration`, `duration_locked`, `visual_style`. The style is a single value and must equal the project style.
- `background`: a `template` from the style, plus `time_of_day` and parameters.
- `characters`: `ref`, `character_id` (from this style's cast), `x`/`y` (frame fractions), `scale`, `facing`, `pose`, `expression`, colours.
- `props`: `ref`, `prop_id`, position, scale, rotation, state parameters (for example a door's `open`, a lamp's `on`).
- `lights` (B4): point and cone lights with position, radius, intensity and colour.
- `texts`: on-screen text with a role (`headline`, `setup`, `payoff`, `label`, `note`, `warning`, `number`, `question`), emphasis words, and start and end times.
- `animation_events`: `action`, `target`, `start`, `end`, `params`.
- `camera` (move: `static`, `push_in`, `pull_out`, `pan_left`, `pan_right`, `tilt_up`, `tilt_down`, `drift`, `shake`) and, for B4, planned `shots`.
- `sound_cues`, `transition`, `narration_segment_ids`.

IDs are restricted to safe characters. Unknown fields are dropped during validation, so they never reach the renderer.

### Actions

The `animation_events` action is one of these.

**Characters**:

- moving: `walk_to`, `run_to`, `jump`, `fall`, `sit`, `stand`, `turn`, `step_back`, `enter`, `exit`;
- looking and hands: `look`, `reach`, `hold`, `push`, `pull`, `wave`, `point`, `pick_up`, `drop`, `give`, `embrace`;
- reactions: `react`, `nod`, `shake_head`, `shrug`, `cower`, `freeze`, `lean_in`, `talk`, `think`, `celebrate`, `slump`, `tremble`, `expression`.

**Props**: `prop_move`, `prop_state`, `prop_reveal`, `prop_hide`, `prop_bounce`, `prop_shake`, `prop_fall`.

**Lights and atmosphere**: `light_on`, `light_off`, `light_flicker`, `light_move`, `shadow_approach`, `ambient_change`.

**Text and effects**: `draw_on`, `text_reveal`, `text_hide`, `emphasis`, `fx`.

**Camera**: `camera_push`, `camera_pull`, `camera_pan`, `camera_shake`, `camera_focus`.

**Keyframe**: `transform` is an explicit keyframe.
- Characters: it moves `x`/`y` and changes `scale` and `opacity`.
- Props: it also changes `rotation`.

  It holds the previous value until `start`, then eases to the new value by `end` (the event's `ease`, default `ease_in_out`).

Easings: `linear`, `ease_in`, `ease_out`, `ease_in_out`, `smoothstep`, `overshoot`, `anticipate`, `anticipate_overshoot`, `elastic_settle`, `bounce`, `step`.

## Rigs (`backend/animation/rig.py`)

Characters are 2D skeletons. Each style supplies its own proportions:

- B1 figures are about 4.3 heads tall;
- B4 figures have a larger round head and gloved hands.

A `Pose` is a set of joint angles: shoulders, elbows, hips, knees, lean, head, plus crouch. `solve_skeleton` turns a pose, a position and a scale into joint positions. `solve_two_bone` IK places a hand exactly on a prop (`reach`, `pick_up`, `hold`), and `bone_lengths_ok` checks that limbs never stretch. Faces (eyes, brows, mouth, blush, sweat) come from the style's expression library. Mouth shapes follow the narration loudness envelope while the character is talking.

## Runtime (`backend/animation/scene_runtime.py`)

`SceneRuntime(scene, style, fmt, W, H)` compiles events into keyframe tracks (`keyframes.TrackSet`) for every actor:

- a character's position, scale, facing, pose blend, expression, opacity and IK targets;
- a prop's transform and state parameters;
- text reveal and emphasis;
- light intensity and position;
- ambient light level;
- camera.

`frame(t)` returns a `FrameState`: plain data that the style draws.

The runtime also analyses motion:

- `local_motion_profile` measures how much the *characters and props* move, excluding the camera.
- The quality system uses it to enforce each style's rule that the picture must change (B1: at least every 2.5 s; B4: no unchanged principal picture over 3 s). A camera move alone never counts.

## Timeline and retiming (`backend/animation/timeline.py`)

`build_timeline` places narration segments in order, with short gaps. Each scene lasts as long as the narration attached to it (plus padding), unless `duration_locked` is set.

When a duration changes, `retime_scene` scales the scene's event times, text times, sound cues and camera shots by `new / old`. The Animation Studio edits the retimed scene, so a keyframe at 2.0 s in the editor is at 2.0 s in the render.

## B4 shot planning (`backend/styles/b4/camera_rules.py`)

- **Short scenes:** a B4 scene of 3 s or less is one shot.
- **Longer scenes** are cut into shots of at most 3 s.
  - Framings cycle wide → medium → close → medium → insert. Each cut snaps just before the next event, so actions start on a fresh shot.
  - A shot frames the target of its upcoming event. A light is never framed alone; it is framed together with the lead character's head.
- **Final pass:** checks where the lead character's face lands on screen.
  - It uses the same clamped-view maths as the runtime, with the rig's real head height for the format.
  - If a shot would put the face in the caption band or above the frame, the planner moves the shot, or widens it if moving is not enough.
  - On a Short the face centre stays between 14% and 62% of the frame height.

## Rendering (`backend/rendering/`)

- **`compositor.SceneRenderer`** draws one frame:
  1. background;
  2. lights and shadows (B4);
  3. props and characters in layer order;
  4. texts;
  5. effects;
  6. the camera transform;
  7. captions in screen space.

  It draws at design resolution scaled to the output width. A preview draws at 44% scale.
- **`sketch` / `canvas`:** hand-drawn line treatment:
  - pressure taper;
  - wobble with deterministic seeds;
  - *line boil* (B1 redraws its wobble every 1/8 s).

  Drawing uses aggdraw anti-aliasing, with an OpenCV fast path when available.
- **`pipeline.render_episode`**:
  1. timeline;
  2. captions (SRT/VTT and burned-in);
  3. the audio mix;
  4. each scene rendered to its own H.264 segment through an FFmpeg pipe;
  5. concat, then mux with AAC;
  6. probe and validate (resolution, fps, codec, pixel format, duration, audio rate).
- **Checkpoints:** each scene segment's file name and checkpoint carry a hash covering:
  - the scene JSON and style version;
  - width, fps, start frame and frame count;
  - the caption cues inside the scene, CRF/preset and `RENDERER_VERSION`;
  - the neighbouring transitions.

  An unchanged scene is reused (its SHA-256 is verified), so editing one scene re-renders only that scene. `RENDERER_VERSION` is increased whenever drawing output changes, which invalidates old checkpoints and preview caches.
- **Cancel and pause:** the worker checks every 15 frames. A cancelled scene's partial file is deleted; finished scenes stay as checkpoints.

## Performance

These figures were measured on the development machine, not the 6 GB i3 target. Each is the final-render time divided by the video length:

- B1 Short: about 2.2× real time;
- B4 Short: about 3.1–3.8× real time (lighting passes).

A 30 s Short therefore takes roughly 1–2 minutes there, and will be slower on an i3. Previews render at 44% scale with fast encoder settings.
