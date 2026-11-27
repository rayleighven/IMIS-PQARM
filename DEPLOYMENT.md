# Production Deployment Guide: Windows Server

This guide outlines deploying the Office Document Records Management System to a Windows office server without active internet connectivity.

## Prerequisites on Windows Server

1. **Python 3.12+ (64-bit)**: Installed for all users with `Add python.exe to PATH` checked.
2. **PostgreSQL 15+**: Installed and running as a Windows Service (`postgresql-x64-XX`).
3. **Node.js is NOT required**: All frontend libraries (Bootstrap 5, Chart.js) are committed in `frontend/static/vendor/`.

---

## 1. Directory Placement

Clone or copy the `records-system` repository to the target server, for instance:
`C:\records-system\`

Ensure appropriate file system permissions are granted to the local service account or administrative user.

---

## 2. Python Virtual Environment Setup

Open PowerShell as Administrator:
```powershell
cd C:\records-system\backend
python -m venv venv
.\venv\Scripts\pip.exe install -r requirements.txt
```

---

## 3. Database & Environment Configuration

1. Create a dedicated database in PostgreSQL:
   ```powershell
   psql -U postgres -h 127.0.0.1 -c "CREATE DATABASE records_db;"
   ```
2. Create `C:\records-system\backend\.env`:
   ```ini
   SECRET_KEY=a-long-cryptographically-secure-random-string
   DEBUG=False
   ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.50
   DB_NAME=records_db
   DB_USER=postgres
   DB_PASSWORD=SecurePassword123
   DB_HOST=127.0.0.1
   DB_PORT=5432
   ```
   *(Replace `192.168.1.50` with the static LAN IP of the office server).*

---

## 4. Database Migrations & Static Files

Run the database migrations and collect static assets:
```powershell
cd C:\records-system\backend
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py collectstatic --noinput
```

WhiteNoise will compress and manifest all static files into `backend/staticfiles/`.

---

## 5. Running the Application via Waitress

Waitress is a production-grade pure-Python WSGI server designed for Windows.

### Manual Launch:
```powershell
cd C:\records-system\backend
.\venv\Scripts\waitress-serve.exe --listen=0.0.0.0:8080 records_system.wsgi:application
```

### Automated Windows Startup (Using Batch Script):
Use `backend\scripts\start_server.bat` in Windows Task Scheduler (Trigger: At startup, Action: Run with highest privileges).

---

## 6. Firewall Configuration

Allow inbound TCP traffic on port 8000 from the local subnet:
```powershell
New-NetFirewallRule -DisplayName "Records Management System (Port 8000)" -Direction Inbound -LocalPort 8000 -Protocol TCP -Action Allow
```

Other office computers on the local network can now open:
`http://<SERVER-LAN-IP>:8000/`

## 7. Backup Management

The system includes automated backup functionality that the Head of Office can trigger manually, and a scheduled daily backup via Windows Task Scheduler.

### Prerequisites
- The `.env` file must contain `BACKUP_DIR=C:\records-system\backups_data` (or a custom path).
- The `pg_dump` command must be available in the system PATH (Part of PostgreSQL installation).
- The PostgreSQL service must be running.

### Manual Backup (via Web Interface)
1. Log in as the Head of Office.
2. Navigate to `http://<SERVER-LAN-IP>:8080/backup-now/`.
3. Click the **"Run Backup Now"** button.
4. The system will execute `pg_dump` and save a date-stamped file (e.g., `records_db_20240115_143000.sql`) to the backup directory.
5. A success message will confirm the backup was created, or an error message will explain any issues.

### Scheduled Daily Backup (Windows Task Scheduler)
1. Open **Task Scheduler** and click **Create Basic Task**.
2. Name it **"Daily Records Backup"**.
3. Trigger: **Daily**, repeat every 1 day, start the task **tomorrow**.
4. Action: **Start a program**.
   - Program/script: `cmd.exe`
   - Add arguments: `/c C:\records-system\backend\scripts\backup_db.bat`
   - Start in (optional): `C:\records-system\backend\scripts\`
5. Click **Finish**.

### Manual Backup via Batch Script
Run the following script directly (or schedule it):
```
C:\records-system\backend\scripts\backup_db.bat
```
This script reads `BACKUP_DIR` from `backend\.env` and creates a date-stamped SQL dump using `pg_dump`. It also deletes backup files older than 30 days.

### Restoring from a Backup
Restoring a backup is not done through the web interface. To restore:

1. Stop the application server.
2. Use PostgreSQL's `psql` command to restore the dump into a database:
   ```powershell
   psql -U postgres -h 127.0.0.1 -d records_db -f "C:\records-system\backups_data\records_db_20240115_143000.sql"
   ```
3. Alternatively, use pgAdmin or the `pg_restore` command:
   ```powershell
   pg_restore -U postgres -h 127.0.0.1 -d records_db "C:\records-system\backups_data\records_db_20240115_143000.sql"
   ```
4. Restart the application server.

### Backup Cleanup
- The `backup_db.bat` script automatically deletes backup files older than 30 days.
- The web interface backup list shows the age (in hours) of each backup, marked with color-coded badges:
  - **Green**: 0-72 hours old
  - **Yellow**: 72-168 hours old
  - **Red**: Older than 168 hours (7 days)

### Test Checklist (from another PC on the same WiFi)
1. Open a browser on another PC on the same local network.
2. Go to `http://<SERVER-LAN-IP>:8000/`.
3. The login page should load successfully.
4. Log in with the Head of Office credentials.
5. Go to the backup management page (`/backup-now/`).
6. Click **Run Backup Now** and verify the success message.
7. Check the backup list page (`/backup/list/`) and verify the new backup appears with correct date, size, and age.
8. Verify the server logs show the backup was completed.
