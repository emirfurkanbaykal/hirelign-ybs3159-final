@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist "uygulama\.venv\Scripts\python.exe" (
  echo Sanal ortam bulunamadi. README.md dosyasindaki kurulum adimlarina bak.
  pause
  exit /b 1
)
"uygulama\.venv\Scripts\python.exe" -I -B "%~dp0yerel_sistem.py" baslat --demo %*
if errorlevel 1 (
  echo.
  if not defined HIRELIGN_BEKLEME pause
  exit /b 1
)
