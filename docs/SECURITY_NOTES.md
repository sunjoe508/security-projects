# Security notes

- Synthetic data only. Do not enter real personal data or biometric material.
- Mock biometric results are not evidence of identity.
- Personnel management requires explicit Administrator, HR Officer, or Super Administrator group membership; a Django staff flag alone does not grant personnel access.
- The synthetic identity simulator remains staff-gated and is not an identity verification service.
- Audit records are protected from edits through the Django admin UI, but this is not cryptographic tamper-proofing.
- Before real data or deployment: add agency-scoped permissions, environment-managed secrets, production security settings, rate limits, MFA, external log storage, tested backups, security review, legal approval, DPIA and data-sharing agreements.
