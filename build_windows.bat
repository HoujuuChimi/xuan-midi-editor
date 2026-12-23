@echo off
setlocal
cd /d "%~dp0"
python build_windows.py %*
if errorlevel 1 (
  echo.
  echo Windows build failed. See messages above.
  exit /b 1
)
endlocal
