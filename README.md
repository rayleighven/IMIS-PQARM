# Office Document Records Management System

A localized, offline-first Office Document Records Management System built for a 4-user office. The system tracks incoming and outgoing documents, announcements, reminders, a dashboard, reports, an activity log, and privacy compliance features.

## Architecture & Tech Stack

- **Backend:** Python 3.12+ / Django 5.2 (Current LTS)
- **Database:** PostgreSQL (with `psycopg` v3)
- **Frontend:** Django Templates with local Bootstrap 5 and Chart.js (No external CDNs; runs completely offline)
- **Static Assets:** WhiteNoise compressed static delivery
- **Production WSGI:** Waitress (optimized for Windows server environments)
- **Exports:** openpyxl (Excel) and ReportLab (PDF)

---

## Directory Structure

```text
records-system/
  backend/                  # Django project root
    manage.py               # Django management utility
    requirements.txt        # Python package dependencies
    .env                    # Active local environment configuration
    .env.example            # Template for environment configuration
    records_system/         # Project configuration (settings, urls, wsgi, asgi)
    accounts/               # Custom user model with roles (head, secretary, staff)
    documents/              # Incoming/outgoing document management & soft delete
    announcements/          # Office-wide notifications
    reminders/              # Task reminders and document follow-ups
    dashboard/              # Summary metrics and shortcuts
    reports/                # Reporting and data export
    auditlog/               # Immutable activity log
    compliance/             # Privacy compliance & data subject requests
    backups/                # Automated & manual database backup management
    media/                  # User uploads & document attachments (ignored by git)
    staticfiles/            # Output directory for collectstatic (ignored by git)
    scripts/                # Server startup and database backup scripts
  frontend/                 # Frontend client assets
    package.json            # Node dependencies (Bootstrap 5 & Chart.js)
    scripts/vendor.js       # Copies vendor files from node_modules to static/vendor
    static/
      css/app.css           # Custom stylesheets
      js/app.js             # Custom UI scripts
      vendor/               # Committed local assets (Bootstrap CSS/JS, Chart.js)
    templates/              # Django templates directory
      base.html             # Common layout, navbar, messages, footer
      accounts/             # Templates for accounts (login, user management)
      documents/            # Templates for documents app
      announcements/        # Templates for announcements app
      reminders/            # Templates for reminders app
      dashboard/            # Templates for dashboard app
      reports/              # Templates for reports app
      auditlog/             # Templates for auditlog app
      compliance/           # Templates for compliance app
      backups/              # Templates for backups app
  README.md                 # Setup guide and developer instructions
  DEPLOYMENT.md             # Production deployment instructions on Windows Server
  .gitignore                # Git ignore rules
```

---

## Setup Instructions

### 1. Developer Machine (Frontend Asset Preparation)
Node and npm are only required on the developer's workstation to pull vendor libraries into `frontend/static/vendor/`. **The office production server does not require Node.js.**

```bash
cd frontend
npm install
npm run vendor
```

This populates `frontend/static/vendor/` with `bootstrap.min.css`, `bootstrap.bundle.min.js`, and `chart.umd.min.js` (including source maps).

### 2. Backend Setup & Virtual Environment

1. Navigate to the `backend/` directory:
   ```bash
   cd backend
   ```
2. Create and activate a Python virtual environment:
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```
3. Install Python dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Configure environment variables:
   Copy `.env.example` to `.env` and fill in your PostgreSQL credentials:
   ```bash
   copy .env.example .env
   ```
   Example settings in `backend/.env`:
   ```ini
   SECRET_KEY=your-secure-random-key
   DEBUG=True
   ALLOWED_HOSTS=localhost,127.0.0.1
   DB_NAME=records_db
   DB_USER=postgres
   DB_PASSWORD=your_postgres_password
   DB_HOST=127.0.0.1
   DB_PORT=5432
   ```

5. Ensure PostgreSQL is running and create the database if not already created:
   ```sql
   CREATE DATABASE records_db;
   ```

6. Run migrations:
   ```bash
   python manage.py migrate
   ```

7. Collect static files:
   ```bash
   python manage.py collectstatic --noinput
   ```

8. Create an initial administrative user (Head of Office):
   ```bash
   python manage.py createsuperuser
   ```

9. Start the local development server:
   ```bash
   python manage.py runserver 127.0.0.1:8080
   ```
   Open your browser to `http://127.0.0.1:8080/`.

---

## Roles & Access Control

The custom User model (`accounts.User`) implements three discrete roles:
1. **Head of Office (`head`):** Full system access, including deleting or restoring documents, archiving announcements, and approving submissions.
2. **Secretary (`secretary`):** Can create, view, and update documents and announcements. New submissions wait for Head approval; only the Head can delete or archive them.
3. **Staff (`staff`):** Can create, view, and update documents and announcements. New submissions wait for Head approval; only the Head can delete or archive them.

All access checks are enforced server-side within Class-Based Views.

---

## Automated Tests

Run the test suite:
```bash
cd backend
python manage.py test accounts
```
