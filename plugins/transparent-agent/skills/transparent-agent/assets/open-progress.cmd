@echo off
rem Opens progress.html beside this file in your browser, kept up to date. Close this window to stop.
where py >nul 2>nul
if %errorlevel%==0 (py "%~dp0open-progress.py" %*) else (python "%~dp0open-progress.py" %*)
