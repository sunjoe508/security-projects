# FOR-SEC | Employee Management and Attendance

FOR-SEC provides separate administrator and employee experiences for employee records,
attendance, reports, controlled imports, and audit history. There is one administrator
account. Employee accounts cannot access administrator pages or the Django admin console.

## Scope

- Employee profile, attendance clocking, reports, imports, database backup, and audit log.
- No identity verification, biometric capture, duplicate detection, or simulation features.
- Do not store national ID numbers, biometric data, or other records outside the agreed
  client data scope.
- Do not expose Django's development server to the public internet.

## Local setup

Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py create_forsec_admin
python manage.py runserver
```

The administrator command creates the single `admin` account and prints its randomly
generated initial password once. Save the password securely. The account is not seeded by
a migration and no default password is stored in source control.

On the administrator's first sign-in, enroll an authenticator app using the required
TOTP setup, then generate and securely save one-time backup tokens from Account Security.
Personnel pages and Django Admin stay blocked until both steps are complete. Employees
continue to sign in with their password.

Open http://127.0.0.1:8000/accounts/login/ . The administrator lands on the management
dashboard. Linked employee accounts land on **My attendance**. The administrator creates
employee user accounts in Django Admin with staff access disabled, then links each user to
an employee profile.

## Administrator and employee areas

The administrator dashboard provides the directory, employee management, attendance
corrections and reports, controlled dataset imports, and audit records. It is protected by
the single superuser account. The management command refuses to create a second
administrator, and the application prevents another superuser from being saved.

An employee signs in with the account linked to their employee profile. Employees can view
their own profile and attendance history and clock in or out. They cannot open another
employee's private profile photo, personnel management pages, or the Django admin console.

Attendance uses the `Africa/Nairobi` timezone and permits one attendance record per
employee per work date. The workday start, grace period, and half-day threshold can be set
in `.env` using the variables shown in `.env.example`.

## Employee data imports and backups

Administrators can preview and import CSV, XLSX, SQLite employee tables, or ZIP archives
containing one supported data file. Imports validate rows and never replace the application
database. SQL scripts and legacy XLS files are rejected.

Local SQLite databases can be backed up and restored with the administrator tools. The
online Render deployment uses PostgreSQL and its managed backup tools. Employee photos
and staged imports are private and are not served from the static-file directory.

## Online deployment

GitHub stores the project; GitHub Pages cannot run Django or PostgreSQL. The repository
contains a Render Blueprint for the web service, PostgreSQL, and persistent private file
storage. Follow [the deployment guide](docs/DEPLOYMENT.md) to provision the online service.

Before real employee data is entered, the client should approve account security, access
permissions, MFA, retention, recovery, and applicable privacy requirements.

The security review and data-flow diagram are in [the threat model](docs/THREAT_MODEL.md).
Report vulnerabilities privately under the process in [SECURITY.md](SECURITY.md); never
post exposed employee data or exploit details in a public issue.
