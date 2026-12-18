@echo off
rem Opens the live terminal UI for progress.json beside this file. Press q or Ctrl+C to stop.
where py >nul 2>nul
if %errorlevel%==0 (py "%~dp0open-progress.py" %*) else (python "%~dp0open-progress.py" %*)
