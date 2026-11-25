@echo off
cd /d "%~dp0"
echo BBC: File - Run test code - select load_support_bbc.txt
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0launch_support_bbc.ps1"
