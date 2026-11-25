@echo off
cd /d "%~dp0"
python "%~dp0plan_editor.py" --sample
if errorlevel 1 pause
