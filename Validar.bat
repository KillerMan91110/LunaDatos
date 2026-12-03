@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
rem Solo comprueba los .txt (no toca el juego)
python herramientas\validar.py
echo.
pause
