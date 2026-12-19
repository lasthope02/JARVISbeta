@echo off
REM Crea (o ricrea) l icona di J.A.R.V.I.S. sul desktop e nel menu Start
cd /d "%~dp0"
call .venv\Scripts\activate.bat
pip install -q pystray pillow
python jarvis_app.py --shortcut
pause
