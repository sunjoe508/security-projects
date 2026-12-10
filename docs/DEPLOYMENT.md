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
   The PostgreSQL allowlist is empty, which blocks public database connections;
   the web service uses Render's internal database URL. Verify the database's
   Networking/Access Control page shows no external IP ranges after applying.
3. Wait for the deploy and `/health/` check to succeed.
4. Open the Render web service Shell and create the one administrator:

   ```sh
   python manage.py create_forsec_admin
   ```

   The command prints a randomly generated initial password once. Store it securely.
5. Sign in with the administrator password, enroll an authenticator app using the TOTP setup flow, then generate backup tokens from Account Security and save them securely. Personnel routes and Django admin remain blocked until both steps are complete.
6. Create individual employee accounts, keep their staff access disabled, and link
   each account to an employee profile. No sample or simulated data is inserted.
7. If a custom domain is used, add it to both `DJANGO_ALLOWED_HOSTS` and
   `DJANGO_CSRF_TRUSTED_ORIGINS` in the service environment, then configure its
   DNS and TLS in Render.

### Administrator authenticator recovery

If the administrator has lost both their authenticator and all backup tokens,
an authorized operator with Render Shell access can reset only that account's OTP
devices. This invalidates its authenticator and backup tokens; the administrator
must sign in with their password, enroll TOTP again, and generate a new backup set.
Run this only after verifying the operator's authorization:

```sh
python manage.py shell -c "from django.contrib.auth import get_user_model; from django_otp.plugins.otp_static.models import StaticDevice; from django_otp.plugins.otp_totp.models import TOTPDevice; user = get_user_model().objects.get(is_superuser=True); TOTPDevice.objects.filter(user=user).delete(); StaticDevice.objects.filter(user=user).delete()"
```

The blueprint's host values use `for-sec.onrender.com`. Render automatically
adds the actual generated hostname to the Django host and CSRF allowlists.

Before public deployment, verify the persistent disk is attached only to the web
service, private media is not exposed as a static or public URL, and the database
has no public IP allowlist entries. Confirm the security-reporting process in
[`SECURITY.md`](../SECURITY.md) works and that the organization has named incident
and data-protection contacts. Require MFA on the GitHub and Render operator accounts,
limit who can change deployment and database settings, and review infrastructure
changes before applying them.

Run `python manage.py check --deploy` with production environment values. The two
HSTS warnings about subdomains and browser preload remain opt-in: enable them only
after confirming every covered hostname supports HTTPS and the domain owner approves
preload. A clean check does not replace verifying Render's database and disk access
controls in its dashboard.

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
must review administrator recovery, employee account provisioning and offboarding,
retention and deletion, incident handling, audit access, data residency, database
and file recovery, and applicable privacy requirements.
Run Django's deployment checks and the project's existing application tests in
the release environment before opening access to users.
