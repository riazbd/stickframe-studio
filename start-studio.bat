@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "URL=http://127.0.0.1:8765"
if not exist ".venv\Scripts\python.exe" (
  echo StickFrame Studio is not installed yet. Run install.bat first.
  pause
  exit /b 1
)
curl.exe -s -o nul -m 2 "%URL%/api/health" && (
  echo StickFrame Studio is already running.
  start "" "%URL%"
  exit /b 0
)
if not exist "frontend\dist\index.html" echo [WARN] The interface is not built - run build.bat. The API will still start.
echo Starting StickFrame Studio...
start "StickFrame Studio server" /min ".venv\Scripts\python.exe" -m backend
set /a tries=0
:wait
set /a tries+=1
curl.exe -s -o nul -m 2 "%URL%/api/health" && goto :up
if %tries% GEQ 45 (
  echo The server did not answer within 45 seconds. Run doctor.bat, or look in logs\ for errors.
  pause
  exit /b 1
)
ping -n 2 127.0.0.1 >nul
goto :wait
:up
echo Running at %URL%  - the server window is minimised; use stop-studio.bat to stop it.
start "" "%URL%"
exit /b 0
