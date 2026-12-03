@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0herramientas\editor-misiones"
start "" http://localhost:8766
python editor.py
pause
