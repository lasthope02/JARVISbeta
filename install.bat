@echo off
setlocal EnableDelayedExpansion
REM Installazione di J.A.R.V.I.S. su Windows
REM Sceglie da solo una versione di Python (3.13 / 3.12 / 3.11 / 3.10). Niente Kokoro: Jarvis parla con Gemini Live.
cd /d "%~dp0"

set "PY="
for %%V in (3.13 3.12 3.11 3.10) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Python non trovato. Installa Python 3.13 da python.org spuntando "Add python.exe to PATH".
  pause & exit /b
)

for /f "delims=" %%v in ('%PY% -c "import sys;print(f'{sys.version_info[0]}.{sys.version_info[1]}')"') do set "PYV=%%v"
echo ^>^> Uso Python %PYV%

REM Se esiste un vecchio ambiente creato con un Python diverso, lo ricreo
if exist ".venv\Scripts\python.exe" (
  for /f "delims=" %%v in ('".venv\Scripts\python.exe" -c "import sys;print(f'{sys.version_info[0]}.{sys.version_info[1]}')"') do set "VENVV=%%v"
  if not "!VENVV!"=="%PYV%" (
    echo ^>^> Ricreo l'ambiente: era Python !VENVV!, ora Python %PYV%
    rmdir /s /q .venv
  )
)

echo ^>^> Creo l'ambiente Python...
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
set "VPY=.venv\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip -q
"%VPY%" -m pip install -r requirements.txt
if not exist .env copy .env.example .env

echo.
"%VPY%" jarvis_app.py --shortcut
echo.
echo Fatto. Apri J.A.R.V.I.S. dall'icona sul desktop.
pause
