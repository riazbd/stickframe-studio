@echo off
rem Registers the hourly agency heartbeat for the current user (no admin rights needed).
cd /d "%~dp0\.."
schtasks /Create /F /SC HOURLY /MO 1 /TN "StickFrame Agency" /TR "\"%CD%\agency-tick.bat\"" /RL LIMITED
schtasks /Query /TN "StickFrame Agency"
