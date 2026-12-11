@echo off
rem StickFrame Agency heartbeat: run by Windows Task Scheduler every hour.
cd /d "%~dp0"
if not exist logs mkdir logs
".venv\Scripts\python.exe" -m agency tick >> "logs\agency.log" 2>&1
