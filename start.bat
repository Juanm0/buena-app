@echo off
title Xuper TV - Editor local
cd /d "%~dp0"
echo Iniciando el editor de Xuper TV en http://127.0.0.1:8765 ...
py -3 server.py
if errorlevel 1 (
  echo.
  echo No se pudo iniciar con "py -3". Probando con "python"...
  python server.py
)
pause
