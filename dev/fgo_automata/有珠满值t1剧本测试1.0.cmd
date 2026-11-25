@echo off
cd /d "%~dp0"
if exist "%~dp0.venv-vision\Scripts\python.exe" (
  "%~dp0.venv-vision\Scripts\python.exe" "%~dp0plan_editor.py" --plan "%~dp0plans\alice-max-t1-test-1.0.json"
) else (
  python "%~dp0plan_editor.py" --plan "%~dp0plans\alice-max-t1-test-1.0.json"
)
if errorlevel 1 pause
