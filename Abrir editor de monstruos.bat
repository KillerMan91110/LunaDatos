@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0herramientas\editor-monstruos"
start "" http://localhost:8767
python editor.py
pause
