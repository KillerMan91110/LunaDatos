@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
rem Valida los .txt, los cifra y los copia al servidor, a ClientePrueba y a datos-qol. Si algo falla no copia nada.
rem   Compilar datos.bat --probar   solo dice que copiaria
rem   Compilar datos.bat --forzar   pisa archivos del juego cambiados a mano
python herramientas\compilar.py %*
echo.
pause
