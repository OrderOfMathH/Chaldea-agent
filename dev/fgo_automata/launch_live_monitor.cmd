@echo off
cd /d "%~dp0"
if not exist ".venv-vision\Scripts\pythonw.exe" (
  echo Missing local vision environment. See docs/TEST_04_VISION_HANDOFF.md.
  pause
  exit /b 1
)
start "" ".venv-vision\Scripts\pythonw.exe" "live_panel.py"
