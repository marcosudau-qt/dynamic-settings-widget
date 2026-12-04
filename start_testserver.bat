@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Virtuelle Umgebung fehlt. Siehe README.md, Abschnitt Installation.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m dynamic_settings_widget.testlab.http_server %*
if errorlevel 1 pause
