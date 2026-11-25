@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "APP=%~dp0dev\fgo_automata"
if not "%~1"=="" goto explicit_args
if exist "%APP%\.venv-vision\Scripts\pythonw.exe" (
  start "" "%APP%\.venv-vision\Scripts\pythonw.exe" "%APP%\launcher.py" --prepare
  exit /b
)
echo Python environment missing: dev\fgo_automata\.venv-vision
echo Please restore the existing environment. No automatic download was performed.
pause
exit /b
:explicit_args
"%APP%\.venv-vision\Scripts\python.exe" "%APP%\launcher.py" %*
exit /b %errorlevel%
