@echo off
setlocal
cd /d "%~dp0"

python tools\pack_code_only.py
echo.
pause
