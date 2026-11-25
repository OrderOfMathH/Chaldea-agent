@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0.venv-vision\Scripts\pythonw.exe" (
  echo Python environment missing: .venv-vision
  pause
  exit /b 1
)
start "" "%~dp0.venv-vision\Scripts\pythonw.exe" "%~dp0plan_editor.py" --calculator
