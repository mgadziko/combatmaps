@echo off
setlocal
where py >nul 2>nul
if errorlevel 1 (
  echo Python 3 was not found. Install Python 3 for Windows, then run this launcher again.
  pause
  exit /b 1
)
py -3 "%~dp0combatmaps.py" %*
if errorlevel 1 pause
