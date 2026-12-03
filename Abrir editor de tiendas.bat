@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0herramientas\editor-tiendas"
start "" http://localhost:8765
python servidor.py
pause
