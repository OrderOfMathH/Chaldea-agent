@echo off
set PYTHONUTF8=1
"%~dp0.venv\Scripts\python.exe" "%~dp0stop.py" --session "%~dp0runs\default"
pause
