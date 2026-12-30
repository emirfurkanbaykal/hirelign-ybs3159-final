@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" goto deps
py -3 -m venv .venv
if errorlevel 1 python -m venv .venv
if not exist ".venv\Scripts\python.exe" goto fail
:deps
if exist ".venv\hazir" goto run
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
echo ok>".venv\hazir"
:run
".venv\Scripts\python.exe" start.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Python 3.11 veya 3.12, internet baglantisi ve 8020 portunu kontrol edin.
pause
exit /b 1