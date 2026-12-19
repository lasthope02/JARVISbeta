@echo off
title Test cervelli di J.A.R.V.I.S.
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" test_cervelli.py --no-relaunch
) else (
  echo Ambiente di Jarvis non trovato: esegui prima install.bat
  pause
)
