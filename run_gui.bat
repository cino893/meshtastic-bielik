@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Virtual environment not found. Run scripts\setup_repo.ps1 first.
  exit /b 1
)
start "" .venv\Scripts\pythonw.exe -m src.gui
