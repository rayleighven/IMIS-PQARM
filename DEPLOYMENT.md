# PQARM IMIS deployment on Windows

This application uses **Django, PostgreSQL and Waitress on port 8081**. Keep deployment inside this project's directory. Do not reuse another system's database, credentials, server port or scheduled tasks.

## Dedicated database (fresh installations only)

The current workstation has already been provisioned. On a new installation, a PostgreSQL administrator creates a new role and database. Choose a new strong password and put the same value in the ignored backend environment file:

```sql
CREATE ROLE pqarm_imis_app LOGIN PASSWORD 'REPLACE_WITH_A_NEW_STRONG_PASSWORD'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE DATABASE pqarm_imis_db OWNER pqarm_imis_app;
```

Do not alter or drop an existing database or an existing application's account. Database identity is checked in [Django settings](backend/records_system/settings.py).

Configure the example environment with the dedicated database name/account, database host and database port. Use a unique Django secret and `DEBUG=False` for production. Allow only the intended application hostnames. Session and CSRF cookie names are already unique to PQARM.

## Install and prepare

```powershell
cd C:\project\IMIS-PQARM\backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py collectstatic --noinput
.\venv\Scripts\python.exe manage.py createsuperuser
.\venv\Scripts\python.exe manage.py check
```

The superuser is created interactively as a PQARM Director. Accounts, passwords and files copied from the existing IMIS installation are preserved; no existing account is reset during upgrades.

## Account email

Configure the outgoing mailbox in the ignored backend environment file using the keys in [the example environment](backend/.env.example). These settings apply only to IMIS:

```dotenv
EMAIL_HOST=your-office-smtp-host
EMAIL_PORT=587
EMAIL_HOST_USER=imis@your-institution.example
EMAIL_HOST_PASSWORD=your-mailbox-app-password-or-smtp-credential
EMAIL_USE_TLS=True
EMAIL_USE_SSL=False
DEFAULT_FROM_EMAIL=imis@your-institution.example
IMIS_PUBLIC_URL=http://127.0.0.1:8081
```

Use the SMTP host, port and authentication method approved for the institution's mailbox. Set `DEFAULT_FROM_EMAIL` to its bare email address. For implicit TLS, use the provider's SSL port with `EMAIL_USE_SSL=True` and `EMAIL_USE_TLS=False`. An approved unauthenticated SMTP relay may leave both mailbox username and password blank. Keep real secrets out of committed files, screenshots and chat.

For staff on another workstation, change `IMIS_PUBLIC_URL` to this IMIS server's reachable office hostname/IP on port 8081; a recipient's own `127.0.0.1` address will not reach this server. Restart only the IMIS Django/Waitress process after editing the environment file. This does not change PostgreSQL or another application's server.

The Director creates an account without password fields. A random 20-character temporary password goes directly to the recipient's required office email, with no copy to the Director. The user must choose a different personal password on first sign-in; temporary credentials expire after 24 hours. The Director can send a fresh credential email from **User management → Email reset**. Add an email address to an existing user's profile before using this action.

SMTP is deliberately the runtime email backend. Console, file-based and dummy backends cannot be used for credential delivery. If email is not configured, the form explains why account creation is unavailable. If the SMTP connection fails or rejects delivery, no new account is committed and an existing password reset is rolled back. SMTP acceptance means the mail server accepted the message; inbox delivery still depends on the mailbox provider. A missing message can be replaced with another **Email reset** after checking the recipient address and spam folder.

Existing accounts retain their current passwords until a successful emailed reset. The first Director can still be bootstrapped interactively with `createsuperuser`; ordinary account creation through the website, including Django admin, uses direct email delivery.

## Start Waitress

```powershell
.\venv\Scripts\python.exe scripts\run_production.py
```

[The startup batch file](backend/scripts/start_server.bat) runs the same command. The default URL is http://127.0.0.1:8081/. The runner fixes the port to 8081 and starts the approved-revision effectivity check inside this application's process.

For an approved office LAN deployment, set `HOST` to the intended server interface for this application only, add that hostname/IP to its allowed hosts, and arrange the institution's TLS/reverse proxy and firewall configuration. The local development setup does not change shared web-server services or firewall rules.

A Windows startup task, if needed, must have a distinct PQARM name, point only to this batch file and use this backend directory as its working directory. Do not modify another system's startup task.

## Back up

```powershell
.\venv\Scripts\python.exe manage.py backup_imis
```

Backups are custom-format `.dump` files under `.runtime/backups/` in this project. The web backup action and batch script call the same guarded service. They use the configured host, database port, name and restricted account. The password is passed to the child process environment, never on the command line.

The pre-enhancement snapshot is retained separately in this directory and is not offered for deletion in the web backup list. Back up `backend/media/` as well: a database dump contains attachment references, not the uploaded file contents. Store approved recovery copies on the institution's designated backup storage.

## Restore

Restore is an administrator operation, not a web action. Inspect the selected archive with PostgreSQL 18 `pg_restore --list` first. Test recovery into a separately provisioned PQARM recovery database before replacing production data.

For a planned production recovery, stop only this application's server, verify that the target is `pqarm_imis_db`, and use PostgreSQL 18 `pg_restore` with explicit host, port, username and database options. Restore the matching private media snapshot, check migration state and verify login, retrieval, revisions and reports before restarting. Never run a restore command against another system's database.

## Upgrade validation

Run the tests in an isolated in-memory database:

```powershell
.\venv\Scripts\python.exe manage.py test --settings=records_system.test_settings --noinput
.\venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\venv\Scripts\python.exe manage.py check
```

Test Director, Secretary and ISO workflows with anonymized records. Validate official authority assignments, numbering, classification and report templates with PQARM. PAASCU/evidence modules and MFA enrollment remain subsequent work; do not treat this local development phase as institutional production acceptance.
