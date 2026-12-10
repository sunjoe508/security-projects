# Security notes

- The application has no identity verification, biometric capture, duplicate detection, or simulation features.
- Personnel management requires the single administrator account. A Django staff flag alone grants no personnel or admin-console access.
- Employees can view only their linked profile, photo, and attendance history; terminated employees are denied employee-facing pages.
- Authentication throttling, production HTTPS and cookie settings, private uploads, CSRF protection, and application-level audit records are configured. Audit records are not cryptographically tamper-proof.
- Administrator TOTP enrollment is enforced before any personnel or Django admin access. Keep the generated backup tokens securely and document administrator recovery.
- Do not enter real employee data until hosting backup and restore are verified, log export and incident response are agreed, and applicable privacy approvals are complete.
- The Render Blueprint blocks external database access. Verify the deployed database allowlist, private disk attachment, and the enabled GitHub private vulnerability-reporting route before launch.
- See [the threat model](THREAT_MODEL.md) for controls, residual risks, and security references.
