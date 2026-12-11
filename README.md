# StickFrame Studio

A local Windows studio for making original animated YouTube Shorts (1080×1920) and long-form videos (1920×1080) in two hand-built visual styles. It runs entirely on your PC, on the CPU, and is designed for modest hardware (tested target: Intel i3, 6 GB RAM).

- **B1 Minimal Line Art**: hand-drawn explainers on warm paper, with expressive stick figures and marker-coloured props.
- **B4 Survival Thriller**: cinematic suspense with round white-headed characters, practical lights and stark shadows.

Each project uses exactly one style, and the two are never mixed.

## What it does

1. **Idea**: generate topic ideas with a free AI model, or type your own. Ideas are scored on curiosity, simplicity, conflict, visual potential and originality. That score is a planning aid, not a view or virality prediction.
2. **Script**: write or generate a script in short narration segments, rewrite one segment at a time, and keep a revision history.
3. **Storyboard**: scene cards with background, characters, props, actions, on-screen text, camera and sound. You can build it with local rules or a free AI model.
4. **Animation Studio**: a timeline editor with keyframes, undo/redo and autosave. It previews exactly the frames the final render will draw.
5. **Voice**: Gemini TTS narration (your voice choice, after an audition) or your own imported recordings.
6. **Render**: a deterministic CPU renderer with a persistent queue, pause/cancel/resume and scene checkpoints. Output is H.264 + AAC 48 kHz with burned-in captions plus SRT/VTT files.
7. **Quality check and review**: automated technical QC is kept separate from your own viewing review, and only a human-approved final can be packaged.
8. **Publishing package**: titles, description, tags, thumbnail and the video, ready for manual upload in YouTube Studio. The app never uploads anything.
9. **Analytics**: manual entry or a YouTube Studio CSV import.

## Free-only by design

`FREE_ONLY_MODE` is enforced by the backend and cannot be switched off from the UI. Text generation uses only models marked free (NVIDIA NIM, OpenRouter `:free`, Cloudflare Workers AI within its daily neuron allowance). The router never switches to a paid model; unknown-cost models stay disabled until you verify them. Daily request caps are enforced locally. See [docs/API_PROVIDERS.md](docs/API_PROVIDERS.md).

API keys are stored in Windows Credential Manager. They are never shown again after saving, never logged, never put in URLs and never sent to the browser.

The studio also works with **no keys at all**: you can write the script yourself, build the storyboard with local rules and import your own narration.

## Quick start

```bat
install.bat        &rem one time: creates .venv, installs packages, checks FFmpeg, builds the UI
start-studio.bat   &rem starts the server and opens http://127.0.0.1:8765
stop-studio.bat    &rem stops it gracefully (renders resume from checkpoints next time)
doctor.bat         &rem checks Python, FFmpeg, database, disk, fonts, keys
build.bat          &rem rebuilds the interface (build.bat test / build.bat release)
```

Full steps: [docs/INSTALLATION.md](docs/INSTALLATION.md). How to make an episode: [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

## Documentation

| Document | Contents |
|---|---|
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Requirements, install, first run, updating, uninstalling |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | The workflow page by page |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Code layout, data flow, security model |
| [docs/API_PROVIDERS.md](docs/API_PROVIDERS.md) | Provider setup, free-tier rules, eligibility, quotas |
| [docs/ANIMATION_ENGINE.md](docs/ANIMATION_ENGINE.md) | Scene model, runtime, renderer, checkpoints |
| [docs/STYLE_B1.md](docs/STYLE_B1.md) / [docs/STYLE_B4.md](docs/STYLE_B4.md) | Style rules and quality criteria |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common problems and fixes |
| [docs/REFERENCE_RESEARCH.md](docs/REFERENCE_RESEARCH.md) | What was learned from the reference repository, and third-party licences |
| [BUILD_STATUS.md](BUILD_STATUS.md) | What is implemented, verified and not yet verified |

## Licences of bundled media

All characters, backgrounds, props, music and sound effects are original and generated procedurally in this repository. The only third-party files are four SIL OFL 1.1 fonts (Nunito, Anton, Caveat, Noto Sans), listed with their checksums in [docs/REFERENCE_RESEARCH.md](docs/REFERENCE_RESEARCH.md). No commercial music is included. Imported media must carry a licence you confirm, and CC-BY imports require attribution text.
