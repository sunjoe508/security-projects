# Deployment configuration

The project is local-first and uses SQLite. These settings make Django's
production mode fail closed when important host or secret configuration is
missing; they do not make SQLite, file storage, permissions, or operations
suitable for real personnel data by themselves.

## Required production environment

Set environment variables through the hosting platform's secret and
configuration manager. Do not put production values in `.env.example`, source
control, or a container image.

```text
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<a randomly generated secret of at least 50 characters>
DJANGO_ALLOWED_HOSTS=hr.example.org
```

Generate a key with Django and store its output in the deployment secret store:

```powershell
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

With `DJANGO_DEBUG=False`, the application requires the secret and host list.
It enables HTTPS redirects, secure session and CSRF cookies, and one-year HSTS
by default. HSTS subdomains and preload remain off unless explicitly enabled.
Only enable either after confirming every affected hostname supports HTTPS.

## Reverse proxies and static files

If TLS terminates at a reverse proxy, set `DJANGO_BEHIND_HTTPS_PROXY=True` only
when that proxy strips any client-supplied `X-Forwarded-Proto` header and writes
the trusted value itself. Otherwise Django could treat an HTTP request as
secure based on a spoofed header.

Set `DJANGO_SECURE_SSL_REDIRECT=False` only when HTTPS is enforced by a trusted
upstream layer. Collect static assets into `staticfiles` with
`python manage.py collectstatic` and serve that directory through the selected
web server or static-file service. Do not expose `private_media` or
`private_backups` as public directories.

Before deployment, configure a supported production database and durable
private file storage, then review permissions, secret rotation, backup recovery,
logging, privacy obligations, and the hosting provider's TLS setup. Run Django's
deployment checks against the final environment as part of release preparation.
