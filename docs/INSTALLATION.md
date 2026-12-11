# Installation (Windows 10/11)

## Requirements

| Item | Needed | Notes |
|---|---|---|
| Windows 10 (1803+) or 11 | yes | `curl.exe` (built into Windows since 1803) is used by the launchers |
| Python 3.11 or 3.12 | yes | Installed separately; StickFrame never modifies it, it only creates `.venv` inside this folder |
| FFmpeg with ffprobe | yes | Needed for rendering. `install.bat` can install it with winget |
| Node.js LTS | only to rebuild the UI | A built UI (`frontend\dist`) is included; Node is needed only for `build.bat` |
| Disk | about 3 GB free | Each final Short render needs roughly 100–300 MB of working space |
| RAM / CPU | 6 GB / any x64 | Rendering uses one worker by default; GPU is not used |

## Install

1. Install Python 3.12 if you do not have it. Use either:
   - `winget install Python.Python.3.12`, or
   - the installer from python.org (tick **Add python.exe to PATH**).
2. Double-click **`install.bat`** in the StickFrame folder. It:
   - finds Python 3.12/3.11 (through the `py` launcher, falling back to `python`);
   - creates `.venv` inside this folder and installs the pinned packages from `requirements.txt`;
   - checks FFmpeg and offers `winget install -e --id Gyan.FFmpeg` if it is missing;
   - builds the UI if `frontend\dist` is missing and Node is available;
   - creates the data folders and database, then runs the diagnostics.
3. If FFmpeg was just installed, close the window and open a new one, so the new PATH is picked up. StickFrame also looks in winget's package folder and in `tools\ffmpeg\bin\` inside this folder.

### The same steps by hand

```bat
cd /d C:\path\to\stickframe-studio
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
winget install -e --id Gyan.FFmpeg
.venv\Scripts\python -m backend --doctor
```

Rebuild the interface (optional, needs Node.js LTS):

```bat
cd frontend
npm ci
npm run build
```

## Run

- **Start:** `start-studio.bat`
  - Starts the server minimised and waits until it answers, then opens `http://127.0.0.1:8765`.
  - If the studio is already running, it just opens the browser, so a second copy is never started.
- **Stop:** `stop-studio.bat`
  - Asks the server to shut down gracefully.
  - A render in progress stops, and its finished scenes are kept as checkpoints. Use **Retry** in the Render Queue to resume it. You can also turn on *auto-resume after restart* in Settings → Render.
- **Check:** `doctor.bat` checks:
  - Python, FFmpeg and ffprobe, and the libx264 encoder;
  - fonts, database integrity and schema version, write access and disk space;
  - the keyring, the UI build and provider keys.

  Missing keys show as `WARN`, because the studio works without them.

The server listens on `127.0.0.1` only, so it is not reachable from other machines.

## Adding API keys (optional)

Open **Settings → Keys** and paste a key. It is stored in Windows Credential Manager under the service name `StickFrameStudio`. After saving you will only see a masked status. Then use **Settings → Providers → Test** to make a real connection test. Provider sign-up and free-tier details are in [API_PROVIDERS.md](API_PROVIDERS.md).

To use Gemini voices, you also need to accept the notice in **Settings → Voice**. On the free tier, Google may use the submitted text to improve its products.

## Where things are stored

| Folder | Contents |
|---|---|
| `data\stickframe.db` | Projects, scripts, storyboards, jobs, settings (SQLite) |
| `projects\<id>\` | Narration audio and project files |
| `renders\<id>\` | Rendered videos, captions, QC reports, scene checkpoints |
| `exports\` | Project export zips and publishing packages |
| `backups\` | Database backups |
| `logs\` | Server logs (secrets are redacted) |

To keep data on another drive, set `STICKFRAME_WORKDIR` (for example `setx STICKFRAME_WORKDIR D:\StickFrameData`) before starting.

## Running the tests

```bat
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest tests -m "not slow and not live"   &rem about 15 s
.venv\Scripts\python -m pytest tests -m slow                      &rem renders real B1/B4 videos, a few minutes
set STICKFRAME_LIVE=1 && set STICKFRAME_LIVE_TTS=1 && .venv\Scripts\python -m pytest tests\live -m live -s   &rem real provider calls with your saved keys
```

Tests use a throwaway data folder and in-memory secrets. They never touch your projects or Credential Manager, except the opt-in live tests, which read your saved keys.

## Sample projects

```bat
.venv\Scripts\python scripts\make_samples.py          &rem builds and renders the B1 and B4 samples
.venv\Scripts\python scripts\make_samples.py --force  &rem rebuilds them
```

Stop the studio before running this. Without a Gemini key, the samples use a synthetic placeholder voice and are flagged *not for publishing*.

## Updating

Replace the code folders (`backend`, `frontend`, `assets`, `prompts`, `docs`, `tests`, the `.bat` files and `requirements*.txt`). Keep `data`, `projects`, `renders`, `exports`, `backups` and `.venv`. Then run `install.bat` again. Database migrations apply automatically at start-up.

`build.bat release` creates a clean copy in `release\StickFrameStudio`, without data, keys, renders or the virtual environment.

## Uninstalling

1. Run `stop-studio.bat`.
2. Delete the folder.
3. To remove saved keys, open **Windows Credential Manager → Windows Credentials** and delete the entries under `StickFrameStudio`, or delete them first in **Settings → Keys**.
