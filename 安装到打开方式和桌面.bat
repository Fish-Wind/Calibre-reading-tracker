@echo off
setlocal
cd /d "%~dp0"

echo [1/2] Installing PyQt6...
python -m pip install -r requirements.txt
if errorlevel 1 ( echo [ERROR] pip install failed. & pause & exit /b 1 )

echo [2/2] Registering Open-With and Desktop shortcut...
python launcher.py --install-windows
if errorlevel 1 ( echo [ERROR] Registration failed. & pause & exit /b 1 )

echo Done!
pause
