@echo off
set PYTHONUTF8=1
"%~dp0.venv\Scripts\python.exe" "%~dp0bridge.py" --session "%~dp0runs\demo-%RANDOM%-%RANDOM%" demo
pause
