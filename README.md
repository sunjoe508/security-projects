# FOR-SEC — Identity Assurance and Personnel

A Django application for personnel records, employee attendance, reports, and audit events,
with a separate identity assurance simulator for synthetic records only. The app is configured
for deployment through the Render blueprint in this GitHub repository.

## Scope and safety

- Keep national ID numbers and biometric data out of the identity assurance simulator.
- Use employee records and photos only after the client approves its privacy, security, and
  retention requirements for the deployed environment.
- Face and fingerprint checks are simulated; they do not perform biometric matching.
- No connection to government systems is included.
- Do not expose the Django development server to the public internet.

## Requirements

- Python 3.11 or newer recommended
- Windows, macOS, or Linux

## Setup (Windows PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo
python manage.py runserver
```

Open http://127.0.0.1:8000/

If PowerShell blocks activation, use:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## Demo flow

1. Sign in with the superuser you created.
2. Open **Identities** and inspect the fictional records.
3. Open **Duplicate scan** to find seeded candidate pairs.
4. Open **Verification simulator** and choose a fictional identity and method.
5. Review the generated audit events.

## Personnel and attendance

Sign in as a Super Administrator or a user assigned to the **Administrator** or
**HR Officer** group to open **Personnel**. Register employees, optionally link each
employee to a normal Django user account, and upload a JPG, PNG, or WebP portrait.
Images are checked, resized to at most 512 by 512 pixels, optimized, stored under the
private `private_media` directory, and served only to the employee and authorized staff.

Employees sign in with their linked user account and use **My attendance** to clock in and
out. The database permits one attendance record per employee per Nairobi work date. The
workday start, late grace period, and half-day threshold can be configured before starting
the server in PowerShell:

```powershell
$env:PERSONNEL_WORK_START = "09:00"
$env:PERSONNEL_LATE_GRACE_MINUTES = "10"
$env:PERSONNEL_MIN_HALF_DAY_MINUTES = "240"
```

HR Officers can manage employee records and attendance after being assigned to the
**HR Officer** Django group. The **Administrator** group grants administrative personnel
access; database imports are restricted to Administrators and Super Administrators. A
Super Administrator is a Django superuser. A generic Django staff flag alone does not
grant access to personnel records.
Groups are created by the personnel migration. Create employee user accounts in Django
Admin with staff access disabled, then link the user to the employee profile.

Attendance can be filtered by date, month, employee, and department and exported as CSV,
Excel, or PDF. The dashboard uses database records; absences are calculated from active
employees without a clock-in on the selected Nairobi date. The current clocking flow does
not capture a second photograph at clock time.

## Employee dataset imports and backups

**DATABASE IMPORT & MANAGEMENT** accepts CSV, XLSX, SQLite files with one recognizable
employee table, or ZIP archives containing exactly one supported data file (up to 20 MB
compressed and 10,000 rows). The import page
previews columns, lets an administrator map them, validates records, detects duplicate
employee numbers, and supports skip, update, or reject policies. Imports run in a database
transaction and never replace existing tables or identity records. SQLite files are opened
read-only and only a recognizable employee table is read. SQL scripts and legacy XLS are
not accepted; arbitrary SQL execution and full database restoration are too risky for the
web import workflow. A ZIP is read in place; its paths are never extracted.

In local SQLite development, Administrators can create and download a consistent database
backup from the import page. The PostgreSQL deployment uses managed hosting backups instead.
Before a non-empty SQLite database is migrated with `manage.py migrate`, the app also
creates a private backup under `private_backups`. Backups and uploaded files are excluded
from version control. Restore is not exposed in the web UI. To restore from the command
line, stop the Django server and all workers, verify the selected backup, then explicitly
confirm the target filename. The command creates a pre-restore backup before replacing
the database:

```powershell
python manage.py restore_sqlite_backup .\private_backups\machine-YYYYMMDDTHHMMSSffffffZ.sqlite3 --app-stopped --confirm db.sqlite3
python manage.py migrate
```

The command only accepts a recognized FOR-SEC SQLite database and writes a
`DATABASE_RESTORED` audit event after recovery. Do not run it while the application is
serving requests.

Install the application and deployment dependencies with `pip install -r requirements.txt`.

## Online deployment

GitHub stores the source and Render Blueprint; GitHub Pages cannot run the Django
backend. See [the FOR-SEC deployment guide](docs/DEPLOYMENT.md) to deploy the linked
GitHub repository to Render with PostgreSQL and persistent private storage.

## Important limitations

The deployment infrastructure is prepared, but the client should complete its production
acceptance before entering real data. Remaining work includes:
- agency-scoped permissions and a proper role model
- monitoring, rate limits, MFA, and external audit log storage
- a formal retention policy and privacy/security review
- an approved biometric provider and lawful integration, if required

SQLite is used for local development. The Render deployment uses managed PostgreSQL.
