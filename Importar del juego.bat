@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
rem Trae a los .txt lo que se haya cambiado directamente en los archivos del juego (no toca el juego)
python herramientas\importar.py
echo.
pause
