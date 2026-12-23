@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0tools\setup.ps1"
if errorlevel 1 (
  echo Setup failed. Check the messages above.
  pause
  exit /b 1
)
echo Setup complete. Launch PdfDesk\PdfDesk.exe.
pause
