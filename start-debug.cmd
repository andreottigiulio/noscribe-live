@echo off
setlocal
cd /d "%~dp0"
set "HF_HOME=%~dp0models"
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
set "PYTHONNOUSERSITE=1"
if not exist "runtime\python\python.exe" (
  echo Runtime mancante: esegui prima setup.cmd
  pause
  exit /b 1
)
"runtime\python\python.exe" "app\main.py"
pause
