# StickFrame Studio: notes for coding sessions

Local Windows app: FastAPI + SQLite backend (`backend/`) and a React/TS/Vite UI (`frontend/`), served at http://127.0.0.1:8765. CPU-only video rendering via FFmpeg. Full spec: `prompt.txt` (not shipped). Progress: `BUILD_STATUS.md`; resume from there.

## Commands
- Run: `.venv\Scripts\python -m backend` (`--port N`, `--doctor`)
- Fast tests: `.venv\Scripts\python -m pytest tests -m "not slow and not live"` (about 15 s)
- Render tests: `-m slow` (B1/B4 finals with ffprobe, a few minutes). Live provider tests: `STICKFRAME_LIVE=1`, `-m live`
- UI: `cd frontend && npm run build` (`tsc -b && vite build`, strict TS)
- Samples: `.venv\Scripts\python scripts\make_samples.py [--force]` (stop the server first)

## Hard rules
- `FREE_ONLY_MODE` is a backend constant. Never add a path that calls a PAID/UNKNOWN model or auto-switches to paid. 402 replies demote models.
- Secrets live only in keyring (`backend/core/secrets.py`). Never return, log or put them in URLs; the frontend never sees them.
- Every file path goes through `resolve_inside` / `assert_allowed` (`backend/core/paths.py`).
- AI output is untrusted data: parse, validate, clamp to the vocabulary; never execute it.
- B1 and B4 are independent packages (`backend/styles/b1`, `b4`). Never import one from the other, and never mix styles in a project (`workflow.assert_single_style`).
- Mutating API calls need the `X-StickFrame: 1` header (the UI's `api.ts` adds it).
- Increase `RENDERER_VERSION` (`backend/rendering/pipeline.py`) whenever drawing output changes. It invalidates scene checkpoints and preview caches.
- Do not claim visual acceptance without looking at rendered frames; do not claim a provider works without a live test.
- Bundled media must be original or license-verified (see `docs/REFERENCE_RESEARCH.md`).

## Testing notes
- `tests/conftest.py` sets `STICKFRAME_WORKDIR`, `STICKFRAME_DB` and `STICKFRAME_TEST_SECRETS=1` *before* importing `backend`.
- Mock the network with `providers.http.set_transport(httpx.MockTransport(...))`, and Gemini with `gemini_tts.set_client_factory`.
- Each test project needs its own script text: the originality check blocks repeated scripts (`tests/scripts.py`).
