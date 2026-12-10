# Security notes

- The application has no identity verification, biometric capture, duplicate detection, or simulation features.
- Personnel management requires the single administrator account. A Django staff flag alone grants no personnel or admin-console access.
- Employees can view only their linked profile, photo, and attendance history.
- Audit records are protected from edits through the Django admin UI, but this is not cryptographic tamper-proofing.
- Before real data or deployment: add agency-scoped permissions, environment-managed secrets, production security settings, rate limits, MFA, external log storage, tested backups, security review, legal approval, DPIA and data-sharing agreements.
