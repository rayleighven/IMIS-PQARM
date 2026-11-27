@echo off
REM Back up only the dedicated PQARM IMIS database.
cd /d "%~dp0\.."
venv\Scripts\python.exe manage.py backup_imis
exit /b %ERRORLEVEL%
