# Project MACHINE — Identity Assurance and Personnel

A local-first Django application for synthetic identity record quality checks, duplicate
candidate review, simulated verification, personnel records, employee attendance, reports,
and audit events. Keep using synthetic identity data in the identity assurance module.

## Scope and safety

- Do not enter real national ID numbers, real personal records, photos, or fingerprints.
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

Sign in as a Django staff user to open **Personnel**. Register employees, optionally link
each employee to a normal Django user account, and upload a JPG, PNG, or WebP portrait.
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

Staff and HR Officers can manage employee records and attendance. HR Officers need to be
assigned to the **HR Officer** Django group; the **Administrator** group or Django staff
flag gives administrative access. Database imports and backups are restricted to
Administrators and Super Administrators. A Super Administrator is a Django superuser.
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

Administrators can create and download a consistent SQLite backup from the import page.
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

The command only accepts a recognized Project MACHINE SQLite database and writes a
`DATABASE_RESTORED` audit event after recovery. Do not run it while the application is
serving requests.

Install the added image and spreadsheet libraries with `pip install -r requirements.txt`.

## Production configuration

Production settings reject a missing or short `DJANGO_SECRET_KEY` and require
`DJANGO_ALLOWED_HOSTS`. HTTPS redirects, secure session and CSRF cookies, and
one-year HSTS are enabled by default when `DJANGO_DEBUG=False`. See
[the deployment guide](docs/DEPLOYMENT.md) before deploying. This project still
uses SQLite and has not been prepared for real personnel or identity data.

## Important limitations

This remains a local development application, not a production HR or identity system. Before using real data, add and test:
- PostgreSQL support and a deployment-specific migration and backup plan
- agency-scoped permissions and a proper role model
- monitoring, rate limits, MFA, and external audit log storage
- a formal retention policy and privacy/security review
- an approved biometric provider and lawful integration, if required

SQLite is used to simplify local setup. PostgreSQL is recommended for later stages.
