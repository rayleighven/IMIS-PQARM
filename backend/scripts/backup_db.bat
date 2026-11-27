@echo off
REM Backup PostgreSQL database for Records Management System
setlocal enabledelayedexpansion

set BACKUP_DIR=%~dp0..\..\backups_data
if not exist "%BACKUP_DIR%" mkdir "%BACKUP_DIR%"

for /f "tokens=2 delims==" %%I in ('wmic os get localdatetime /value') do set dt=%%I
set TIMESTAMP=%dt:~0,8%_%dt:~8,6%
set BACKUP_FILE=%BACKUP_DIR%\records_db_%TIMESTAMP%.sql

echo Backing up database to %BACKUP_FILE%...
pg_dump -U postgres -h 127.0.0.1 -F p -d records_db > "%BACKUP_FILE%"

if %ERRORLEVEL% equ 0 (
    echo Backup completed successfully.
) else (
    echo Backup failed! Error code: %ERRORLEVEL%
)

