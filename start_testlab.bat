@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Virtuelle Umgebung fehlt. Bitte zuerst ausfuehren:
  echo   py -3.12 -m venv .venv
  echo   .venv\Scripts\python -m pip install -e ".[dev]"
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m dynamic_settings_widget.testlab %*
if errorlevel 1 pause
