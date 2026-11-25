@echo off
cd /d "%~dp0"
python "%~dp0plan_editor.py" --plan "%~dp0plans\script01_t1_review.json"
if errorlevel 1 pause
