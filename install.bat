@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title StickFrame Studio - install
echo.
echo  StickFrame Studio installer
echo  Everything is installed inside this folder (.venv). Your system Python is not changed.
echo.

rem ---- 1. Python 3.11 or 3.12 -------------------------------------------------------
set "PY="
if exist ".venv\Scripts\python.exe" goto :have_venv
for %%V in (3.12 3.11) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; raise SystemExit(0 if sys.version_info[:2] in ((3,11),(3,12)) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo [FAIL] Python 3.11 or 3.12 was not found.
  echo        Install it from https://www.python.org/downloads/windows/ ^(tick "Add python.exe to PATH"^),
  echo        or run:  winget install Python.Python.3.12
  echo        then run install.bat again.
  goto :fail
)
echo [....] Creating the virtual environment with %PY%
%PY% -m venv .venv || goto :fail
:have_venv
echo [ OK ] Python environment: .venv

rem ---- 2. Python packages -------------------------------------------------------------
echo [....] Installing Python packages (first time takes a few minutes)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --upgrade pip || goto :fail
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :fail
echo [ OK ] Python packages installed

rem ---- 3. FFmpeg ----------------------------------------------------------------------
".venv\Scripts\python.exe" -c "from backend.rendering.encoder import find_tool; raise SystemExit(0 if find_tool('ffmpeg') and find_tool('ffprobe') else 1)" >nul 2>&1
if errorlevel 1 (
  echo [WARN] FFmpeg was not found. It is required to render videos.
  echo        Option A: winget install Gyan.FFmpeg   ^(then open a new window^)
  echo        Option B: unzip an FFmpeg build so that tools\ffmpeg\bin\ffmpeg.exe exists in this folder.
  choice /C YN /M "Install FFmpeg now with winget"
  if not errorlevel 2 winget install -e --id Gyan.FFmpeg
) else (
  echo [ OK ] FFmpeg found
)

rem ---- 4. Interface -------------------------------------------------------------------
if exist "frontend\dist\index.html" (
  echo [ OK ] Interface already built ^(run build.bat to rebuild^)
) else (
  where npm >nul 2>&1
  if errorlevel 1 (
    echo [WARN] The interface is not built and Node.js was not found.
    echo        Install Node.js LTS ^(winget install OpenJS.NodeJS.LTS^) and run build.bat.
  ) else (
    call build.bat nopause || goto :fail
  )
)

rem ---- 5. Check -----------------------------------------------------------------------
echo.
".venv\Scripts\python.exe" -m backend --doctor
echo.
echo Installation finished. Start the studio with start-studio.bat
pause
exit /b 0

:fail
echo.
echo Installation stopped. Fix the message above and run install.bat again.
pause
exit /b 1
