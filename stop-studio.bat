@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "URL=http://127.0.0.1:8765"
curl.exe -s -o nul -m 2 "%URL%/api/health"
if errorlevel 1 (
  echo StickFrame Studio is not running.
  if exist "data\stickframe.pid" del "data\stickframe.pid" >nul 2>&1
  exit /b 0
)
echo Stopping StickFrame Studio (a running render resumes from its last finished scene next time)...
curl.exe -s -o nul -m 5 -X POST -H "X-StickFrame: 1" "%URL%/api/system/shutdown"
set /a tries=0
:wait
set /a tries+=1
ping -n 2 127.0.0.1 >nul
curl.exe -s -o nul -m 1 "%URL%/api/health"
if errorlevel 1 goto :stopped
if %tries% LSS 15 goto :wait
rem Graceful stop did not finish: end only the python process whose id the server recorded.
if not exist "data\stickframe.pid" goto :stopped
set /p SFPID=<"data\stickframe.pid"
tasklist /FI "PID eq %SFPID%" /FI "IMAGENAME eq python.exe" | find /I "python.exe" >nul && taskkill /PID %SFPID% /T /F >nul
del "data\stickframe.pid" >nul 2>&1
:stopped
echo Stopped.
exit /b 0
