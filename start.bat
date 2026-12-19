@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
start "" cmd /c "timeout /t 2 >nul & start http://127.0.0.1:8765"
python server.py
