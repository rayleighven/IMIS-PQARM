# PQARM Integrated Management Information System

A local Django management system for PQARM at Holy Name University. This project uses **port 8081 only** and its own PostgreSQL database. Other projects, services and databases are outside this checkout's scope.

The **PQARM Smart Logo and Digital Office Profile** adds public `/pqarm` and `/pqarm/scan` pages, an approved dynamic organizational hierarchy, personnel photographs and a role-controlled **Manage Office Profile** module. See [installation, migrations, file inventory and testing instructions](SMART_LOGO.md).

## Implemented first phase

- Director: office overview, controlled revision reviews, personnel administration, reports and audit oversight.
- Secretary: office directory, document registration, masterlist, change-request intake and assigned administrative activities.
- ISO Staff: controlled-document revisions, assigned change requests, internal audits, findings, root-cause analysis and corrective actions.
- Shared: role-specific sidebar, authorized search, My Work, deadline/review notifications, private document previews, Excel/PDF exports and activity history.
- All office roles can register documents and upload the initial file. Registered files are immediately available within the chosen access scope. Controlled revisions follow the recorded review and effectivity workflow.
- PAASCU accounts have authorized repository access. Accreditation, THE/WURI evidence tracking and PAASCU action plans are scheduled for a later module. The dashboard does not invent evidence progress before that module exists.

Existing administrator accounts retain their passwords and are mapped to the Director role. Existing generic staff accounts become ISO Staff. Newly created Django superusers receive the Director role.

### Account creation and password delivery

The Director enters the user's name, unique office email, username and role in **Administration → User management → Register New User**. With **Create account & email user**, IMIS emails a random temporary password. With **Create account & get setup link**, the Director privately shares a one-time link so the user can choose a password even without an outgoing mailbox. The user sets a personal password and acknowledges the privacy policy before accessing the workspace.

Setup links and temporary passwords expire after 24 hours. **New setup link** replaces the link for a user awaiting their first password. **Email reset** sends a fresh temporary password to the address in the user's profile, invalidating the previous password and existing sessions after successful delivery. Personal passwords are stored as hashes.

Emailed credentials use this project's outgoing SMTP mailbox. If sending fails, the submitted email action is rolled back and the Director can create the account with a setup link. See [email setup](DEPLOYMENT.md#account-email).

## Local startup (PowerShell)

```powershell
cd C:\project\IMIS-PQARM\backend
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py runserver 127.0.0.1:8081
```

Open http://127.0.0.1:8081/. The existing VS Code task **IMIS-PQARM: Run Django on 8081 (venv)** starts the same server. A bare `runserver` command also defaults to 8081; other ports are rejected by this project's entry point.

For a fresh checkout, create the virtual environment and install [backend/requirements.txt](backend/requirements.txt), create the dedicated database/account described in [DEPLOYMENT.md](DEPLOYMENT.md), and configure [backend/.env.example](backend/.env.example) as the ignored active environment file. Create the initial Director interactively:

```powershell
.\venv\Scripts\python.exe manage.py createsuperuser
```

No Node process is needed at runtime. Bootstrap and Chart.js are local assets for offline use.

## Database and browser isolation

- Database: `pqarm_imis_db`; application role: `pqarm_imis_app`, with no superuser, database-creation or role-creation privileges.
- Settings reject an unrelated database name before management commands run.
- Database/mailbox credentials belong only in the ignored backend environment file and are never embedded in startup or backup commands. User passwords are stored as hashes in the dedicated IMIS database.
- Browser cookies: `pqarm_imis_session` and `pqarm_imis_csrf`.
- Uploads: `backend/media/`; static output: `backend/staticfiles/`.
- Backups and temporary checks: ignored `.runtime/` inside this project.
- Automated tests use a separate in-memory SQLite database and separate test media. They never run against an existing PostgreSQL database.

The one-time [isolation utility](backend/scripts/isolate_database.py) preserves the original IMIS tables and copies them into the dedicated database before changing this project's environment. It refuses to overwrite an existing destination database or account.

## Workflow rules

### Documents and requests

New documents default to Director/Secretary access plus their author, primary assignee and explicitly authorized personnel. The Director can select broader office/ISO sharing or a restricted scope. Access is checked on list, search, preview, download and exports.

A Secretary upload creates a revision awaiting Director review. Controlled revisions have separate approval and effectivity dates. New draft files remain private to the author and Director; approved prior versions stay retrievable. Director assignment of a document controller grants access to the linked document without replacing its original assignee.

Requests move through received, assigned, in progress, review, completed, returned or cancelled. Completion requires an approved resulting revision. Every transition stores the actor, time and note.

Approved future-dated revisions become effective through a server maintenance check every minute. The same check runs under the development server and the Waitress runner. It can also be invoked manually:

```powershell
.\venv\Scripts\python.exe manage.py activate_document_versions
```

### Activities

Create a top-level activity/project and optional child tasks. Only the Director assigns other personnel or changes an existing deadline. Staff record progress, accomplishments and evidence, then submit for Director verification. Completed dashboard totals count verified top-level activities once; overdue indicators exclude completed and cancelled work. Project completion requires its outstanding child tasks to be finished.

### ISO audits

Record an audit, findings, root-cause analysis and one or more corrective actions. Action owners submit implementation details and an approved document version as evidence. The Director or a designated ISO verifier checks the action; the owner/implementer cannot verify their own work. A finding closes only when every corrective action is verified and a root cause is recorded. Reopening requires a decision note.

The Director grants the designated ISO verifier capability on the user's role-edit page. Official classification names and numbering conventions remain office-configurable inputs rather than hard-coded institutional policy.

### Retention

Controlled versions and documents linked to protected workflows are retained. The legacy disposal route cannot destroy controlled records. For eligible unversioned records, files are deleted only after the database transaction commits.

## Tests and checks

Run from the backend directory:

```powershell
.\venv\Scripts\python.exe manage.py test --settings=records_system.test_settings --noinput
.\venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\venv\Scripts\python.exe manage.py check
```

The suite covers access restrictions, document/file visibility, revision approval, request completion, accomplishment verification, audit closure, dashboard drill-downs, report exports and existing document features. The retained document-dashboard helper has its own test-only URL configuration; the production dashboard is covered by `workspace.tests`.

## Backups

```powershell
.\venv\Scripts\python.exe manage.py backup_imis
```

The command and [backup batch script](backend/scripts/backup_db.bat) use the active Django database configuration, include its explicit host/port, and refuse to target any database other than `pqarm_imis_db`. PostgreSQL 18 backup tools must be installed. Restore instructions and production startup are in [DEPLOYMENT.md](DEPLOYMENT.md).

## Remaining modules

PAASCU program/cycle monitoring, THE/WURI requirement/evidence tracking, self-surveys and accreditation action plans follow this phase. MFA enrollment, file malware scanning, OCR and official report templates are not implemented in this phase. Confirm institutional approvals, document numbering, audit classifications and report formats before production adoption.
