# Architecture

StickFrame Studio is one local process:

- a **FastAPI** server bound to `127.0.0.1:8765`;
- a **SQLite** database;
- background **job workers** running as threads in the same process;
- a **React/TypeScript** single-page UI, built by Vite and served by FastAPI from `frontend/dist`.

Rendering is CPU-only: Pillow/aggdraw (with an optional OpenCV fast path) draws frames, which are piped into FFmpeg.

```
Browser (React SPA, hash router)
   │  fetch /api/*   (mutations carry X-StickFrame: 1)
   ▼
FastAPI  ── guard middleware: Host allow-list + header check
   ├─ routes_system     health, doctor, settings, secrets (write-only), dashboard, styles, shutdown
   ├─ routes_providers  providers, models, connection tests, usage, TTS voices/audition
   ├─ routes_projects   projects, ideas, scripts, storyboards, segments, tracks, timeline, export/import
   └─ routes_media      jobs, outputs, files, waveforms, studio frames, library, review, publishing, analytics
        │
        ├─ story/ content/ storyboard/   workflow + generation + validation
        ├─ providers/                    free-only text router, Gemini TTS, quotas, cache
        ├─ animation/ styles/ rendering/ scene runtime → style drawing → frames → FFmpeg
        ├─ audio/ captions/              narration, procedural sound, mixer, caption timing
        ├─ quality/ review/ publishing/  technical QC, human review, package export
        └─ jobs/                         persistent queue + workers (render lane, task lane)
   ▼
SQLite (data/stickframe.db, WAL)      files: projects/ renders/ exports/ backups/ logs/
```

## Code layout

| Package | Responsibility |
|---|---|
| `backend/api` | App factory, security middleware, the four routers |
| `backend/config` | Constants, formats (Short 1080×1920 / Long 1920×1080, 30 fps), default settings, `FREE_ONLY_MODE` |
| `backend/core` | Path confinement (`resolve_inside`, `assert_allowed`), IDs/time, logging with secret redaction, keyring secrets |
| `backend/database` | SQLAlchemy models (29 tables), numbered migrations, settings/activity repo, daily backup |
| `backend/providers` | Text providers (NVIDIA, OpenRouter, Cloudflare), Gemini TTS, eligibility rules, model catalog, quotas, response cache, HTTP client |
| `backend/content` | Idea and script generation prompts, JSON repair for model output, script model and local checks, idea scoring |
| `backend/storyboard` | Scene schema (pydantic), vocabulary, the rule-based builder, AI storyboard sanitising |
| `backend/story` | Project lifecycle, versions, the episode workflow (script → storyboard → segments), export/import |
| `backend/animation` | Rigs, keyframes and easing, the timeline (narration-driven scene timing and retiming), the scene runtime, motion analysis |
| `backend/styles` | `base_style` interface, registry, and the independent **b1/** and **b4/** packages (characters, backgrounds, props, palette, typography, camera, motion, sound, openings, validators) |
| `backend/rendering` | Canvas and sketch geometry, text, the scene compositor, the render pipeline (checkpoints), the FFmpeg encoder/probe |
| `backend/audio` | WAV I/O, narration processing, procedural SFX/ambience/music, the mixer (ducking, loudness normalisation, true-peak limit) |
| `backend/captions` | Word timing, phrase cues, burned-in caption drawing, SRT/VTT |
| `backend/quality` | Technical QC on the rendered file, contact sheets |
| `backend/review` | Human review records and approval rules |
| `backend/publishing` | Metadata, thumbnail, package export |
| `backend/analytics` | Manual records, YouTube Studio CSV import, comparisons |
| `backend/assets` | Library seeding, prop geometry, licensed imports |
| `backend/jobs` | The queue (states, pause/cancel/retry, checkpoints, restart recovery) and job handlers |
| `frontend/src` | `App.tsx` (shell and router), `api.ts`, `ui.tsx` (shared hooks/components), `pages/` (12 pages), `styles.css` |

## Data flow for one episode

1. **Project.** Created with one style, frozen as a snapshot of the style version and config. A project's style can only be changed explicitly, with confirmation, and never per scene.
2. **Idea → script.**
   - `content.engine` asks the router for JSON.
   - `jsonfix` repairs and validates the reply against pydantic models.
   - `check_script` runs local checks.
   - A script revision is saved, and approval requires no error-level failures.
3. **Storyboard.**
   - Built by `builder.build_rule_based`, or by the AI path followed by `sanitize` (unknown vocabulary is dropped, with notes).
   - Validated as `Storyboard`, then stored as a revision with `Scene` rows.
   - `assert_single_style` rejects any scene with another style's label, characters or backgrounds.
4. **Narration.**
   - One `AudioSegment` per script segment. Sources are Gemini TTS, an imported file or the synthetic placeholder.
   - Changing the text marks the audio *stale*.
5. **Timeline.**
   - `animation.timeline.build_timeline` places narration and sets each scene's duration from its narration.
   - `retime_scene` scales unlocked scenes' events, texts, sound cues and camera shots, so the studio and the renderer use the same times.
6. **Render job**, via `rendering.pipeline.render_episode`:
   1. timeline;
   2. captions;
   3. audio mix (`audio.mixer`);
   4. per-scene segments, each drawn by `SceneRenderer` → `SceneRuntime.frame(t)` → style drawing → `FrameEncoder` (FFmpeg pipe);
   5. concatenate and mux;
   6. `probe_summary` and output validation.
7. **QC** (`quality.technical`): frozen picture, black frames, motion density, loudness and true peak, clipping, caption timing and glyphs, narration completeness, plus each style's own checks. Results go to `QualityReport`.
8. **Review → publish.**
   - A human review is recorded per output.
   - Approval requires a final render with real narration whose technical QC passed.
   - The package export re-checks the approved file's SHA-256.

## Jobs

`RenderJob` rows are the queue.

- **States:** QUEUED → RUNNING → (PAUSED ↔ RUNNING) → COMPLETED / FAILED / CANCELLED.
- **Lanes:** two. `render` has 1–2 workers (setting); `task` has 1 worker and handles AI and TTS jobs.
- **Pause and cancel:** cooperative. The worker calls `ctx.check()` every 15 frames.
- **Checkpoints:** each rendered scene segment is stored with a content hash covering:
  - the scene JSON, the style id and version;
  - width, fps, start frame and frame count;
  - captions, CRF/preset, the renderer version and the neighbouring transitions.

  A retry or re-render reuses any segment whose hash and file SHA-256 still match.
- **Restart recovery:** `recover_on_startup` marks RUNNING (or paused-while-running) jobs as FAILED, with a note and Retry. With *auto-resume*, it re-queues them instead.

## Security model

- **Network:** binds to `127.0.0.1` only. The middleware rejects any `Host` other than `127.0.0.1`/`localhost`, which blocks DNS rebinding. Every POST/PUT/PATCH/DELETE under `/api` must carry `X-StickFrame: 1`. CORS is not enabled, so a web page in another origin cannot add that header and cannot drive the API. Responses set `nosniff`, `no-referrer` and `DENY` framing.
- **Secrets:**
  - stored with `keyring` in Windows Credential Manager (service `StickFrameStudio`);
  - the API accepts writes and returns masked status only;
  - values are registered with the log redactor;
  - never placed in URLs (providers use `Authorization` headers);
  - never sent to the frontend.

  An environment-variable fallback is read-only. Tests use an in-memory store (`STICKFRAME_TEST_SECRETS=1`).
- **Files:** every path served or written goes through `resolve_inside` / `assert_allowed`, limited to the projects, renders, exports, backups, assets, cache, tmp and imports folders, with traversal rejected. Uploaded file names are sanitised, and type and size are checked. Imported zips accept only expected member names and sizes.
- **Untrusted AI output:** parsed as JSON data only, validated against schemas, and clamped to the style vocabulary. It is never executed, and never used as a path or a URL.
- **Free-only:** `FREE_ONLY_MODE` is a backend constant. `eligibility.check` blocks PAID, DISABLED and UNKNOWN models, Cloudflare paid-only models, and models whose free status is stale. A 402 / payment-required reply demotes the model to UNKNOWN. Local quotas stop requests before a provider limit is reached.

## Frontend

React 19 with no UI framework. One stylesheet holds the design tokens:

- graphite and slate surfaces;
- bone text;
- a single lamp-amber accent;
- pencil-blue for information;
- Nunito for the UI, with Caveat for hand-written accents (both bundled OFL fonts).

`useLoad` and `useJob` (polling) handle data. Pages never receive secrets. The Animation Studio sends draft scene JSON to `POST /api/projects/{id}/studio/frame` and shows the JPEG that the real renderer produced. This keeps preview and final pixel-identical in layout.

## Tests

`tests/` (pytest) covers:

- security (traversal, masking, the guards);
- eligibility, and the router with a mocked network (fallback, 402 demotion, quota, cache);
- Gemini TTS with a fake client (consent, allow-list, quota);
- content, storyboard and style isolation;
- captions, and the mixer's loudness target;
- transform keyframes;
- recovery and backup;
- API end-to-end;
- `slow`: B1 and B4 final renders checked with ffprobe, plus checkpoint reuse;
- `live`: opt-in real provider calls.
