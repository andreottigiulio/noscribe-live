@echo off
setlocal
cd /d "%~dp0"
set "HF_HOME=%~dp0models"
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
set "PYTHONNOUSERSITE=1"
if not exist "runtime\python\python.exe" (
  echo Prima esecuzione: scarico Python portatile, dipendenze e modello Whisper ^(~500 MB^) ...
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
  if errorlevel 1 (
    echo.
    echo Setup non riuscito: controlla la connessione a Internet e riprova.
    pause
    exit /b 1
  )
)
"runtime\python\python.exe" "app\diag.py"
pause
