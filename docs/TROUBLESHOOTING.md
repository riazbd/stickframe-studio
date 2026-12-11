# Troubleshooting

Start with **`doctor.bat`**. It checks:

- Python, FFmpeg and ffprobe, and the libx264 encoder;
- fonts, database integrity and schema version, write access and disk space;
- the keyring, the UI build and provider keys.

A `FAIL` line comes with a fix. `WARN` lines are optional features.

Server logs are in `logs\`. Keys and tokens are redacted there.

## Installing and starting

| Symptom | Cause and fix |
|---|---|
| `Python 3.11 or 3.12 was not found` | Install Python 3.12 (`winget install Python.Python.3.12`, or python.org with *Add to PATH*), open a new window, and run `install.bat` again. Other Python versions are left alone. |
| `pip install` fails | Check the internet connection. Behind a proxy, set `HTTPS_PROXY` first. Then run `install.bat` again; it is safe to repeat. |
| `FFmpeg was not found` | Run `winget install -e --id Gyan.FFmpeg` and open a **new** window. Or unzip a build so that `tools\ffmpeg\bin\ffmpeg.exe` and `ffprobe.exe` exist inside the studio folder. |
| `start-studio.bat`: *did not answer within 45 seconds* | Run `doctor.bat`. Check the minimised *StickFrame Studio server* window, or `logs\`, for the error. Antivirus first-run scans can make the first start slow; try again. |
| `Port 8765 is already in use` | Another copy is running. `start-studio.bat` then just opens the browser. Run `stop-studio.bat` first if it is stuck. If another program uses 8765, start with `.venv\Scripts\python -m backend --port 8770` and open that port. |
| The page shows *Frontend not built* | Run `build.bat` (needs Node.js LTS: `winget install OpenJS.NodeJS.LTS`). |
| `Host not allowed` | Open `http://127.0.0.1:8765`, not the PC's network name or IP. The studio is local-only by design. |
| `stop-studio.bat` says *not running*, but a window is still open | Close the server window. Interrupted renders resume from checkpoints on the next start. |

## Keys and providers

| Symptom | Cause and fix |
|---|---|
| *No verified-free text model is configured* or *All free providers failed or are exhausted. Nothing was generated.* | No key is saved, every eligible model hit its limit, or every model is UNKNOWN. Add a key (Settings → Keys), press **Test**, and check Settings → Providers. You can always write the script yourself and use **Rules** for the storyboard. |
| **Test** shows `401` / `403` | The key is wrong or lacks permission. Save it again; the old value is replaced. For Cloudflare, the token needs *Workers AI* permission and the account id must match. |
| A model turned UNKNOWN by itself | The provider returned *payment required* (402). StickFrame demotes the model instead of risking a charge. For OpenRouter this happens with a negative credit balance. Re-verify the model only after checking your account. |
| *Free status last verified … (> 30 days)* | Settings → Providers → **Verify**: confirm the model is still free and note where you checked. |
| *Local daily request limit reached* / *Neuron ceiling would be exceeded* | A local cap was reached. Caps reset at midnight UTC. You can raise them in Settings → Providers, up to the hard caps. |
| `Keyring` check fails | Windows Credential Manager is not reachable, for example on a locked-down account. As a read-only fallback, set the key as an environment variable (see `.env.example`); the app reads but never writes it. |

## Voice

| Symptom | Cause and fix |
|---|---|
| *Accept the Gemini free-tier data-use notice…* | Settings → Voice: read the free-tier data notice and turn consent on. |
| *Segment too long* | One segment is over 1,800 characters. Split it in the Script Editor. |
| Audio is marked **stale** | The segment text changed after its audio was made. Regenerate or re-import it; a final render needs fresh audio for every segment. |
| *Final render needs narration for every segment* | Generate or import the missing segments in Audio Studio. A placeholder voice is accepted for test renders, but the output is flagged *not for publishing*. |
| Imported narration is rejected | Use WAV, MP3, M4A/AAC, OGG, FLAC, Opus or WebM audio under 150 MB that FFmpeg can decode. Library music and SFX imports are limited to 60 MB. |

## Rendering

| Symptom | Cause and fix |
|---|---|
| The render fails with *Only … GB free disk space* | Free space on the data drive (the minimum is set in Settings → Render, default 2 GB), or move the data folder with `STICKFRAME_WORKDIR`. Render folders of finished projects (`renders\<project id>\`) can be deleted; missing checkpoints are simply redrawn next time. |
| The render is very slow | Use **Preview** while iterating; it renders at 44% scale with fast encoder settings. Keep render workers at 1 on a 2-core CPU. Close other heavy programs. Only edited scenes re-render, because unchanged scenes come from checkpoints. |
| A job shows FAILED with *Interrupted by restart* | The app stopped during the render. Press **Retry**; finished scenes are reused. Turn on *auto-resume after restart* in Settings → Render to do this automatically. |
| *ffmpeg closed the pipe* / *ffmpeg exited* | The FFmpeg build is broken or lacks libx264. Run `doctor.bat`; reinstall with `winget install -e --id Gyan.FFmpeg`. |
| QC fails `narration_real` | The render used the synthetic placeholder voice. Replace it with Gemini or imported narration. |
| QC fails `loudness` / `true_peak` | Usually a very loud imported music or SFX file. Lower its track volume in Audio Studio and render again. |
| QC fails `frozen_picture` / `motion_density` | Some stretch of the video does not change enough. Add an action, expression or prop interaction in the Animation Studio at the reported time. |
| Captions show boxes (□) | The text uses characters outside the bundled fonts. The QC report lists them under `caption_glyphs`. Rephrase, or keep to Latin script. |

## Publishing

| Symptom | Cause and fix |
|---|---|
| **Approve** is refused | Approval needs a *final* render with real narration whose technical QC passed, and you must tick that you watched it in full, at normal speed and at phone size. |
| *Export package* says the video changed | The file no longer matches the SHA-256 recorded at approval, for example after a re-render. Review and approve the new final. |
| CSV import finds no rows | Export from YouTube Studio → Analytics → Advanced mode → *Content* table, as CSV under 5 MB. |

## Data and recovery

- **Database:** `data\stickframe.db` is copied into `backups\` once a day at start-up, and the last 7 copies are kept. To restore one, stop the studio and copy a backup over `data\stickframe.db`.
- **A project you might break:** Projects → **Versions** → *Snapshot* before big edits. **Export** gives a portable zip.
- **Start completely fresh** (deletes all projects): stop the studio, delete `data\stickframe.db`, then start again. Your keys stay in Credential Manager.
