# FOR-SEC deployment

## Hosting model

GitHub hosts the source repository and deployment configuration. GitHub Pages
only serves static sites and cannot run this Django application or its database.
The included `render.yaml` configures Render as the application host. Render can
connect to the GitHub repository and redeploy after changes are pushed to `main`.

The blueprint provisions a paid Django web service, managed PostgreSQL, and a
persistent private disk for employee photos, staged imports, and local operational
files. It enables generated production secrets, HTTPS, static-file collection,
database migrations, and a database-backed health check. Review Render's current
prices before applying the blueprint. Persistent disks are available on paid
services, are attached to a single instance, and prevent horizontal scaling and
zero-downtime deploys. For a scaled service, move private uploads to a private
object-storage service before adding instances.

## First deployment

1. Sign in to Render and create a **Blueprint** from the GitHub repository
   `sunjoe508/security-projects`.
2. Review the services and database defined in `render.yaml`, including their
   current cost, region, storage size, and backup policies. Apply the blueprint.
3. Wait for the deploy and `/health/` check to succeed.
4. Open the Render web service Shell and create the first administrator:

   ```sh
   python manage.py createsuperuser
   ```

5. Sign in, create individual user accounts, and link each account to an employee
   profile. The deployment does not run `seed_demo`; demo identities are not
   inserted into the client's database.
6. If a custom domain is used, add it to both `DJANGO_ALLOWED_HOSTS` and
   `DJANGO_CSRF_TRUSTED_ORIGINS` in the service environment, then configure its
   DNS and TLS in Render.

The blueprint's host values use `for-sec.onrender.com`. Render automatically
adds the actual generated hostname to the Django host and CSRF allowlists.

## Production security configuration

With `DJANGO_DEBUG=False`, Django requires a secret key of at least 32 characters,
a non-empty host list, a PostgreSQL `DATABASE_URL`, and an explicit
`DJANGO_MEDIA_ROOT`. It enables HTTPS redirects, secure session and CSRF cookies,
one-year HSTS, and WhiteNoise static serving. The Render blueprint generates the
secret, uses managed PostgreSQL, and mounts private storage under `/var/data`.

Do not commit secrets, client records, employee photos, SQLite databases, or
backups. Employee photos and import files are served only through permission-
checked application views; never publish the private disk as a static directory.
For PostgreSQL, use the hosting provider's managed database backup and recovery
tools. The application's downloadable full-database backup is SQLite-only.

## Before real client use

This deployment setup is a production hosting baseline, not a completed privacy,
security, or operational approval. Before entering real employee data, the client
must review role assignments, account provisioning and offboarding, MFA, password
recovery, retention and deletion, incident handling, audit access, data residency,
database and file recovery, and applicable privacy requirements. The identity
assurance module remains a simulator and must only use synthetic identity data.
Run Django's deployment checks and the project's existing application tests in
the release environment before opening access to users.
