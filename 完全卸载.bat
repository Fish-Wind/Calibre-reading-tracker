@echo off
setlocal
cd /d "%~dp0"

python tools\uninstall_cli.py
echo.
pause
