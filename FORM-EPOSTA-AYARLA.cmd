@echo off
setlocal
cd /d "%~dp0"
if exist "%LocalAppData%\Python\pythoncore-3.12-64\python.exe" (
  "%LocalAppData%\Python\pythoncore-3.12-64\python.exe" -I -B "%~dp0form_eposta.py"
) else (
  py -3.12 -I -B "%~dp0form_eposta.py"
)
if errorlevel 1 (
  echo Python 3.12 ve tkinter kurulumunu kontrol et.
  pause
)
