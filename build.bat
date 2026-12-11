@echo off
setlocal EnableExtensions
rem Builds the interface into frontend\dist.
rem   build.bat            build the interface
rem   build.bat test       build, then run the fast test suite
rem   build.bat release    build, run tests, and copy a clean copy into release\StickFrameStudio
rem   add "nopause" to any of these to skip the final pause
cd /d "%~dp0"
set "DO_TEST=" & set "DO_REL=" & set "NOPAUSE="
for %%A in (%*) do (
  if /I "%%~A"=="test" set "DO_TEST=1"
  if /I "%%~A"=="release" (set "DO_TEST=1" & set "DO_REL=1")
  if /I "%%~A"=="nopause" set "NOPAUSE=1"
)
where npm >nul 2>&1
if errorlevel 1 (
  echo [FAIL] Node.js / npm not found. Install Node.js LTS: winget install OpenJS.NodeJS.LTS
  goto :fail
)
pushd frontend
if not exist "node_modules" (
  echo [....] Installing interface packages
  call npm ci --no-audit --no-fund || (popd & goto :fail)
)
echo [....] Building the interface
call npm run build || (popd & goto :fail)
popd
echo [ OK ] Interface built: frontend\dist

if defined DO_TEST (
  echo [....] Running the test suite ^(fast tests; render tests: .venv\Scripts\python -m pytest tests -m slow^)
  ".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements-dev.txt || goto :fail
  ".venv\Scripts\python.exe" -m pytest tests -q -p no:cacheprovider -m "not slow and not live" || goto :fail
)

if defined DO_REL (
  echo [....] Preparing release\StickFrameStudio
  if exist "release\StickFrameStudio" rmdir /s /q "release\StickFrameStudio"
  robocopy backend "release\StickFrameStudio\backend" /E /XD __pycache__ /XF *.pyc /NFL /NDL /NJH /NJS /NP >nul
  robocopy frontend "release\StickFrameStudio\frontend" /E /XD node_modules /XF tsconfig.tsbuildinfo /NFL /NDL /NJH /NJS /NP >nul
  robocopy assets "release\StickFrameStudio\assets" /E /NFL /NDL /NJH /NJS /NP >nul
  robocopy prompts "release\StickFrameStudio\prompts" /E /NFL /NDL /NJH /NJS /NP >nul
  robocopy docs "release\StickFrameStudio\docs" /E /NFL /NDL /NJH /NJS /NP >nul
  robocopy tests "release\StickFrameStudio\tests" /E /XD __pycache__ /NFL /NDL /NJH /NJS /NP >nul
  robocopy . "release\StickFrameStudio" *.bat *.md requirements*.txt .env.example .gitignore /XF prompt.txt /NFL /NDL /NJH /NJS /NP >nul
  echo [ OK ] Release folder: release\StickFrameStudio  ^(no data, keys, renders or virtual environment included^)
)
if not defined NOPAUSE pause
exit /b 0
:fail
if not defined NOPAUSE pause
exit /b 1
