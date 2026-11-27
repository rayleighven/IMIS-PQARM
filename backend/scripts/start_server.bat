@echo off
REM Start production Waitress server on Windows
cd /d "%~dp0\.."
echo Starting Office Document Records Management System...
call venv\Scripts\activate.bat
venv\Scripts\python.exe scripts\run_production.py
pause
