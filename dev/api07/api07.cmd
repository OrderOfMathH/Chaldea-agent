@echo off
setlocal
if "%~1"=="" (
    python -B "%~dp0client.py"
    pause
    exit /b 0
)
python -B "%~dp0client.py" %*
exit /b %errorlevel%
