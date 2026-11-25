@echo off
if exist "%~dp0.venv-vision\Scripts\pythonw.exe" (
    start "" "%~dp0.venv-vision\Scripts\pythonw.exe" "%~dp0plan_editor.py" %*
    exit /b
)
python "%~dp0plan_editor.py" %*
if errorlevel 1 pause
