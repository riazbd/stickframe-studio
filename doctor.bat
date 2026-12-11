@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [FAIL] .venv is missing - run install.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m backend --doctor
set RC=%ERRORLEVEL%
echo.
curl.exe -s -o nul -m 2 "http://127.0.0.1:8765/api/health" && (echo [ OK ] Server is running at http://127.0.0.1:8765) || (echo [INFO] Server is not running ^(start-studio.bat^))
echo.
pause
exit /b %RC%
