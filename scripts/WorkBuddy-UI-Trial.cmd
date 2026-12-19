@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
set "PLAYWRIGHT_BROWSERS_PATH=%CD%\work\browsers"
set "PYTHONUTF8=1"
chcp 65001 >nul
if not exist ".venv\Scripts\python.exe" (
  echo TestOS project environment missing. See docs/workbuddy-ui-trial.md
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -u scripts\check-agent-tour.py
set "outcome=%ERRORLEVEL%"
echo Exit code %outcome%
pause
exit /b %outcome%
