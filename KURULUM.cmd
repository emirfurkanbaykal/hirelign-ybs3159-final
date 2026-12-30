@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
py -3.12 --version >nul 2>&1
if errorlevel 1 (
  echo Python 3.12 bulunamadi: https://www.python.org/downloads/
  goto fail
)
if not exist "uygulama\.venv\Scripts\python.exe" py -3.12 -m venv uygulama\.venv
if errorlevel 1 goto fail
"uygulama\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r uygulama\requirements.txt pytest==9.1.1
if errorlevel 1 goto fail
if not exist "crm\.venv\Scripts\python.exe" py -3.12 -m venv crm\.venv
if errorlevel 1 goto fail
"crm\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r crm\requirements.txt
if errorlevel 1 goto fail
py -3.12 yerel_hazirlik.py --init
if errorlevel 1 goto fail
echo.
echo Kurulum tamam. Anahtarsiz deneme icin DEMO.cmd, gercek OpenAI icin API-AYARLA.cmd ve BASLAT.cmd
if not defined HIRELIGN_BEKLEME pause
exit /b 0
:fail
echo Kurulum tamamlanamadi. Yukaridaki hataya bakin.
if not defined HIRELIGN_BEKLEME pause
exit /b 1
