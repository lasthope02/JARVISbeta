@echo off
title Accelera la voce di J.A.R.V.I.S. con la scheda video
cd /d "%~dp0"
echo Installo il motore che fa generare la voce Kokoro alla scheda video (DirectML: NVIDIA, AMD, Intel)...
echo.
".venv\Scripts\python.exe" -m pip uninstall -y onnxruntime
".venv\Scripts\python.exe" -m pip install onnxruntime-directml
echo.
echo Fatto. Riapri Jarvis dall'icona: in PERSONALIZZA - VOCE vedrai se Kokoro usa la scheda video e quanto e' veloce.
pause
