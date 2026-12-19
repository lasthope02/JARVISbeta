@echo off
title Aggiorna J.A.R.V.I.S.
cd /d "%~dp0"
echo Installo i componenti nuovi (es. controllo del volume)...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
echo.
echo Fatto. Riapri Jarvis dall'icona sul desktop.
pause
