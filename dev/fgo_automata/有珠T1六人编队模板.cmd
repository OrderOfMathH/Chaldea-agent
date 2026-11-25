@echo off
if exist "%~dp0.venv-vision\Scripts\pythonw.exe" (
    start "" "%~dp0.venv-vision\Scripts\pythonw.exe" "%~dp0plan_editor.py" --plan "%~dp0plans/alice-t1-ui05-template.json"
    exit /b
)
python "%~dp0plan_editor.py" --plan "%~dp0plans/alice-t1-ui05-template.json"
if errorlevel 1 pause
