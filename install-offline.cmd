@echo off
setlocal
cd /d "%~dp0"
set "PY=server\zotero-pdf2zh-next-venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Run setup.cmd first.
  pause
  exit /b 1
)
"%PY%" -I -X utf8 tools\install_model.py
if errorlevel 1 (
  echo Offline installation failed. See README.md for manual install.
  pause
  exit /b 1
)
pause
