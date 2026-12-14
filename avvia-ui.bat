@echo off
cd /d "%~dp0"
if exist "%~dp0Scripts\python.exe" (
  "%~dp0Scripts\python.exe" -m src.ui.app
) else (
  py -3 -m src.ui.app
)
if errorlevel 1 pause
