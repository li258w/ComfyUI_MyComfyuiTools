@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PY=D:\Tools\Python\3.12\python.exe
if not exist "%PY%" (
  echo [ERROR] Python not found: D:\Tools\Python\3.12
  pause
  exit /b 1
)
echo Starting importer... close this window to quit.
echo.
"%PY%" "%~dp0gui.py"
echo.
echo [Exited with code %ERRORLEVEL%]
if exist "%~dp0gui_error.log" (
  echo --- last error ---
  powershell -NoProfile -Command "Get-Content '%~dp0gui_error.log' -Tail 20"
)
pause
