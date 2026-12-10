# FOR-SEC threat model

This model covers the current Django personnel and attendance application and its
Render deployment. It assumes the host, TLS termination, Python runtime, and
PostgreSQL service are maintained by their providers. It does not claim protection
from a compromised administrator device, malicious hosting staff, or coercion.

The Razer incident is a useful operational checkpoint: a publicly reachable,
misconfigured data service exposed customer information, and a researcher report
did not promptly reach the security team. This project uses PostgreSQL rather than
Elasticsearch, but the exposure and escalation failures still apply. The Render
Blueprint now blocks external database connections; deployment must verify that
setting and the private report route before storing real data.

## Data flow and trust boundaries

```mermaid
flowchart LR
    Internet["Internet / attacker"] --> TLS["HTTPS and Render proxy"]
    Admin["Single administrator"] --> TLS
    Employee["Employee account"] --> TLS
    TLS --> Django["Django app\nCSRF, auth, Axes, role checks"]
    Django --> DB[("PostgreSQL\nprofiles, attendance, audit, Axes")]
    Django --> Files[("Private persistent disk\nphotos and staged imports")]
    Admin -->|"authorized actions"| Django
    Django -->|"permission checked"| Admin
    Django -->|"owner scoped"| Employee
    GitHub["GitHub source and deploy"] -->|"release pipeline"| Django
    Host["Render operations and backups"] --> DB
    Host --> Files
```

## Threats, controls, and remaining work

| Threat | Current controls | Status / next action |
| --- | --- | --- |
| Password guessing, credential stuffing, or login spraying | Axes records attempts in PostgreSQL; locks by username or source IP after five failures for 30 minutes; successful login clears attempts. | Implemented. Confirm rate-limit behavior and trusted client IP handling in the deployed proxy. |
| Stolen administrator password | TOTP is required for administrator sessions and Django admin; password-only sessions are logged out and must reauthenticate before OTP enrollment. Admin routes remain blocked until backup tokens have been generated. Employees retain password-only sign-in. | Implemented. Store one-time backup tokens securely and document operator recovery for a lost authenticator. |
| Stolen or fixed session cookie | Django session rotation on login, HTTP-only and Secure production cookie, SameSite=Lax, eight-hour lifetime, browser-close expiration, HTTPS redirect and HSTS. | Implemented. Revoke sessions and rotate the Django secret after suspected exposure. |
| Employee accessing another employee's records or photo | Owner checks on profile, attendance, and photo routes; private media storage; terminated employees are denied employee pages. | Implemented in app views. Recheck when adding routes or alternate storage. |
| Employee gains administrator access | Sensitive personnel views and admin console require active superuser status; staff status alone is insufficient; a signal rejects a second superuser through application writes. | Implemented. The single-admin invariant is application-enforced, not a database constraint; keep database credentials restricted. |
| Forged attendance or cross-site request | Clock actions require POST and Django CSRF; one record per employee/work date is a database constraint; clock changes and audit events share a transaction. | Implemented. Administrator corrections remain privileged and audited. |
| Malicious or oversized upload | File-size caps, bounded CSV/XLSX/SQLite/ZIP parsing, path and symlink checks, image format validation and resizing, uploads stored outside static files. | Implemented. Keep parser libraries patched and maintain upload limits at the proxy too. |
| Importing malicious or incorrect records | Preview and field validation before commit; SQL and legacy XLS rejected; import rows are capped; import actions require administrator. | Implemented. Review every preview before import; no file parser can prove the source data is truthful. |
| Exfiltration of database, photos, or backups | Private storage; admin-only backup endpoint; no-store backup responses; local DB and media are ignored by Git. | Implemented baseline. Verify hosting backup access, encryption, retention, restore drills, and file-storage access. |
| Admin or attacker alters audit evidence | Audit events are append-only through the application admin UI and mutation transactions include their audit event. | **Residual risk.** A database or hosting administrator can alter/delete events; export logs to an independent append-only service. |
| Denial of service | Authentication throttling, upload and row-count limits, bounded dashboard result sets. | Partial. Add edge request limits and alerting; test behavior under load. |
| XSS or unsafe browser content | Django template autoescaping; imported and uploaded content is rendered as text; content type sniffing disabled. | No known unsafe rendering pattern found. Add a restrictive Content Security Policy during a separate template review. |
| Dependency or release compromise | Dependencies declared in `requirements.txt`; deployment migration and static collection are automated; secret values are environment-managed. | **Residual risk.** Versions are range-constrained, not lockfile-pinned; add dependency vulnerability monitoring and reviewed releases. |
| Employee offboarding failure | Terminated profile status denies employee pages and clocking. | Implemented for app access. Also disable the associated Django account promptly and verify the admin offboarding workflow. |
| Data loss or recovery failure | PostgreSQL is managed; SQLite backup/restore path verifies integrity and retains a pre-restore copy. | **Operationally unverified.** Set backup retention and recovery objectives and perform a restore drill before production use. |
| Public cloud datastore or storage misconfiguration | Render Blueprint uses the internal PostgreSQL URL, sets an empty external IP allowlist, and mounts employee files on a private persistent disk. | The YAML is configured. Verify deployed database access control and disk attachment after every infrastructure change. |
| Vulnerability report is misrouted or ignored | `SECURITY.md` directs reports to GitHub private vulnerability reporting and defines escalation actions. | **Operational checkpoint.** Enable and test GitHub private reporting; name monitored security and data-protection contacts before public deployment. |
| Compromised GitHub or hosting operator account changes exposure settings | The source code defines production hosts, database access, secure cookies, private storage, and MFA for the app administrator. | **Operational checkpoint.** Enable MFA on GitHub and Render accounts; restrict infrastructure permissions; review changes to database networking and storage access. |

## Security references

- [Django 5.2 security guidance](https://docs.djangoproject.com/en/5.2/topics/security/)
- [Django 5.2 deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)
- [django-axes installation and configuration](https://django-axes.readthedocs.io/en/stable/)
- [django-two-factor-auth installation](https://github.com/jazzband/django-two-factor-auth/blob/master/docs/installation.rst)
- [django-two-factor-auth access enforcement](https://github.com/jazzband/django-two-factor-auth/blob/master/docs/implementing.rst)
- [OWASP Authentication Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html)
- [OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
- [Render Blueprint database IP allowlists](https://render.com/docs/blueprint-spec)
- [Render Postgres external access controls](https://render.com/docs/postgresql-creating-connecting)
- [Singapore High Court Razer decision](https://www.elitigation.sg/gdviewer/gd/2022_SGHC_310/pdf#page=13)
