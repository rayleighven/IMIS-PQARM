@echo off
REM Start production Waitress server on Windows
cd /d "%~dp0\.."
echo Starting Office Document Records Management System...
call venv\Scripts\activate.bat
waitress-serve --listen=0.0.0.0:8000 records_system.wsgi:application
pause
