# Security notes

- Synthetic data only. Do not enter real personal data or biometric material.
- Mock biometric results are not evidence of identity.
- This scaffold uses `is_staff` as a simple development gate, not a production role system.
- Audit records are protected from edits through the Django admin UI, but this is not cryptographic tamper-proofing.
- Before real data or deployment: add agency-scoped permissions, environment-managed secrets, production security settings, rate limits, MFA, external log storage, tested backups, security review, legal approval, DPIA and data-sharing agreements.
