# User guide

StickFrame Studio walks one episode through seven steps. The project bar at the top of every page shows the current project and how far it has got:

1. Idea
2. Script
3. Storyboard
4. Animation
5. Audio
6. Render
7. Publish

Every page works on the **current project**. Pick one on Projects, or open a link with `?project=<id>`.

## Dashboard

The Dashboard gives an overview of:

- projects, split into drafts and completed episodes;
- render jobs, both running and failed;
- provider health, and Gemini TTS status (key and consent);
- storage use per folder and free disk space;
- the latest exports and recent activity.

Quick actions: **New Short**, **New Long-form**, **Open Project** and **Continue Rendering**. Continue Rendering jumps to the queue when a job is paused or failed.

## Create Episode

Fill in the episode fields:

- topic and working title;
- premise and content pillar;
- audience and language;
- format (Short 9:16 or Long-form 16:9) and target duration;
- **style**: pick a card in the gallery (code-engine styles: B1 Minimal Line Art, B4, B9 Whiteboard Animation; more are being added);
- the AI provider to try first;
- TTS voice and narration direction;
- free-form creative instructions.

**Save preset** stores the current choices under a name (up to 30 presets).

Next, ideas:

- **Generate ideas** asks the free text router for candidates. **Add idea** lets you write your own.
- Each idea shows a score breakdown: curiosity, simplicity, conflict, visual potential, originality and style fit. It is a heuristic planning score, *not* a prediction of views.
- **Choose** an idea to continue. B4 ideas also carry the two-line opening ("If you hear knocking…" / "…don't answer").

If no AI key is set, idea generation explains why it cannot run and creates nothing. Add your own ideas instead.

### B9 Whiteboard Animation

In B9, one pen draws the whole video on a white canvas, one line after another: figures, objects, handwritten labels and arrows. Nothing is drawn twice at the same moment.

- **Writing.** Scene words are written letter by letter in hand printing. B9 can write printable Latin text (English and similar). The storyboard check flags any other script, such as Bangla. Use the TTF caption fallback for captions in that language.
- **Captions.** One gray handwritten line at a time, with no box or outline.
- **Canvases.** In the Storyboard scene editor, a scene marked **continue canvas** keeps the previous scene's finished drawing and adds to it. Otherwise the scene is a clean cut to a fresh white canvas. Kept elements show as *predrawn*.
- **Drag.** The storyboard action `drag` (with `x`, `y` for the destination) selects a finished label or object, moves it into place, and releases it. A selection box and a mouse pointer appear only while the drag runs, and the pen waits until it is done. Every B9 film gets at least one drag; if you plan none, one is added for you.
- **Exports.** They include `licenses/HERSHEY_NOTICE.txt`, the notice for the stroke alphabet behind the handwriting.

## Projects

- A table of all projects, with filters for style, format, archived and search.
- Actions:
  - rename and duplicate;
  - **Versions**: snapshot or restore a full copy of script and storyboard;
  - **Export**: a zip with script, storyboard, narration audio and procedural tracks;
  - archive and delete (you must type the project name);
  - **Import** a zip exported from StickFrame.
- An imported project becomes a new project. Rendered videos are not included in the zip; render again after importing.

## Script Editor

- The script is a list of narration segments, each with a beat (hook, setup, build, turn, payoff, call to action).
- Edit the text directly. **Rewrite with AI** regenerates only the selected segment, and you can give an instruction such as "shorter" or "more tension".
- **Checks** run locally:
  - length versus target duration;
  - a short hook, a turn or payoff beat, and segment length;
  - stock filler phrases and repetition;
  - unsourced factual claims (a warning);
  - originality against your earlier scripts (an error at 25% or more 5-gram overlap).
- **Approve** is enabled when no error-level check fails. **History** keeps every revision.

## Storyboard

- Build the storyboard with **Rules** (local, instant, no AI) or **AI** (free text router). The AI output is validated and cleaned. Anything outside the style's vocabulary (unknown characters, backgrounds, props or actions) is removed and listed.
- Scene cards show:
  - a rendered thumbnail and the narration;
  - background, characters, props and actions;
  - on-screen text, camera and sound;
  - duration.
- Actions: **reorder** (arrows), **duplicate**, **delete**, edit the duration (lock it to stop narration retiming), and **replace** background, characters or props from the style's library.
- Validation issues are listed under the cards. A scene that would mix styles is rejected.
- **Places** (styles with painted backgrounds, such as B4):
  - The panel above the cards lists every place: a place name, or the background template, at a time of day. Each place has one painting shared by all its shots.
  - **Paint N places** paints every place that still uses the hand-built background. **Repaint** makes a new version of one place.
  - **N versions** lets you switch back to an earlier painting.
  - In the scene editor, **Place name** groups shots into one place. Clearing **Painted background** keeps that shot hand-built.
  - See `docs/PAINTER.md` for what each painter costs and how paintings fit the scene.

## Animation Studio

The editor for one scene at a time.

- **Viewport**: the exact frame the renderer will draw at the playhead, captions included. Play, pause, scrub, or step with ← / →.
- **Layers**: characters, props, texts and lights in the scene. Select one to edit its start position, pose, expression or colour.
- **Timeline**: lanes for each layer, plus camera, narration, captions and sound.
  - Drag a clip to move it, or drag its edge to change its length.
  - Select a layer and use **Add at playhead** (an action) or **Add keyframe at … s** in the inspector.
  - **Transform** keyframes move, scale, rotate (props) or fade a layer between two times with an ease.
- **Inspector**: edit the selected event (action, target, times, parameters) or sound cue.
- **Undo / Redo** (Ctrl+Z / Ctrl+Y). **Delete** removes the selected clip. Changes autosave after a short pause. If the storyboard was approved, the change creates a new draft revision.
- **Preview with sound** renders this scene with its audio mix as a short video job.

Narration timing drives scene length. When narration changes, unlocked scenes are retimed and their events scale with them, so what you see here is what renders.

## Audio Studio

- **Segments**: each narration segment with its waveform, source (Gemini, Kokoro, imported or placeholder) and a *stale* marker when the text changed after the audio was made.
  - Per segment you can generate, regenerate, play, import a WAV/MP3/FLAC, or create a placeholder.
  - **Generate all** creates every missing segment with Gemini TTS.
  - Gemini's free tier allows only about 10 voice requests a day. If that limit runs out during **Generate all**, the whole video is voiced with the local **Kokoro** voice instead, including segments Gemini already made, so one video never mixes two voices. Locked segments and your own recordings are kept. After that, the project stays on Kokoro. Turn this off or choose the Kokoro voices in Settings → Voice.
- **Voice**: audition voices with a sample line before choosing one. Auditions use your Gemini quota.
- **Tracks**: music, ambience and sound-effect tracks, each with start, volume, fades and ducking under the voice.
  - Sources are the built-in procedural sounds, or imported files with a verified licence.
- **Mix preview**: the style's automatic sound plan plus your tracks, mixed and normalised to the delivery loudness target (−14 LUFS integrated, true peak ≤ −1 dBTP).

**Placeholder voice.** The *placeholder* is a synthetic test voice for timing work only. A render that uses it is flagged *not for publishing*, and its final can never be approved.

## Render Queue

- **Start renders**:
  - **Preview**: about 44% scale, fast;
  - **Opening**: the first 20 seconds;
  - **Final**: full resolution, and every segment needs non-stale audio;
  - **Scene**: one scene only.
- The job table shows:
  - state (QUEUED, RUNNING, PAUSED, FAILED, COMPLETED, CANCELLED) and stage;
  - current scene, progress, elapsed time and error.
- Actions: **pause**, **resume**, **cancel**, **retry**. Retry reuses the scene checkpoints whose content did not change, so only edited scenes are redrawn.
- **Outputs**: watch the video, open the QC report, and download the video, SRT or VTT.

The queue survives restarts. A job that was running when the app stopped is marked FAILED with a recovery note, and **Retry** resumes it.

## Publishing Studio

**Review tab**:

1. Watch the final yourself, all of it, at normal speed and at phone size, and tick the viewing boxes.
2. Mark each style criterion pass, fail or not applicable.
3. Choose one outcome:
   - **Approve**: only allowed for a final with real narration whose technical QC passed;
   - **Request changes**;
   - **Reject**.

Automated QC never approves anything by itself.

**Package tab**:

1. Edit the title, description and tags. Hashtags and the category are filled in for you.
2. **Create thumbnail** draws an opening story frame with the style's title treatment.
3. **Export package**: the approved video, SRT/VTT captions, thumbnail, metadata, quality report and font licences, as a folder in `exports\`.

The export is refused if the video changed after approval (checked by SHA-256). Upload it yourself in YouTube Studio.

## Analytics

- Add results by hand per video: views, watch time, average view duration and % viewed, impressions, CTR, stayed-to-watch %, subscribers, likes, comments and shares, plus the hook and pillar.
- Or import a YouTube Studio *Content* CSV, up to 5 MB.
- **Compare by** style, pillar or format: videos, total and average views, CTR, average view duration and % viewed.

## Asset Library

- **Characters**: each style's original cast, with pose and expression previews.
- **Props** and **backgrounds**: everything the storyboard vocabulary allows, previewed in style.
- **Sounds**: listen to the procedural sound effects, ambience and music profiles.
- **Imports & licences**: add your own images, music or sound effects. You must:
  - pick a licence (own work, CC0, CC-BY 4.0, royalty-free licensed, public domain, other verified);
  - confirm you have the rights;
  - give attribution text for CC-BY.

  Files are type-checked and stored under `data\imports`.

## Settings

- **Providers**:
  - router order (which provider is tried first);
  - the **Order** column: which model inside a provider is tried first (lower first);
  - per-provider **Test** (a real request) and **Sync models**;
  - add a model;
  - set daily and per-minute caps;
  - verify a model's free status with a source note.

  FREE_ONLY_MODE is shown as locked.
- **Scene painter**: turn painting on or off, set the painter order (Kaggle first on your free weekly GPU hours, then Cloudflare, then Modal), see Modal spend against StickFrame's monthly limit and the whole-workspace ceiling (**Read Modal's bill** checks the live figure), and set Cloudflare's pictures per day.
- **Keys**: password fields that save to Windows Credential Manager. Afterwards you see only "saved" and a masked hint.
- **Voice**: the Gemini free-tier data notice and consent switch, TTS model, default voice, and request limits; the Kokoro fallback switch and its female and male voices (Kokoro runs offline; install it with `scripts\get_kokoro.py`).
- **Render**: workers (1–2), quality (CRF/preset), audio bitrate, preview scale, the minimum free disk space, and auto-resume after restart.
- **System check**: the same checks as `doctor.bat`.
