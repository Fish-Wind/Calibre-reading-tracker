@echo off
setlocal
cd /d "%~dp0"

start "" pythonw "%~dp0launcher.py"
exit /b 0
