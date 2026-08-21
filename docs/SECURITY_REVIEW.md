# Client Isolation Security Review

## Review Record

- Date: 2026-08-20
- Release: 0.9.0 isolation preview
- Reviewer: independent read-only code review agent
- Scope: identity, authorization, private composition, storage, artifacts,
  OIDC/UI, readiness, migration, observability, packaging, and release governance
- Critical findings: 0
- High findings: 0
- Medium findings: 0
- Low findings: 0

The final review followed two remediation passes. Resolved findings included
unauthenticated development access, broad component roots, migration symlink and
write hardening, telemetry attribute allowlisting, contract-version propagation,
private policy-pack exclusion, and wheel/sdist credential scanning.

## Limitations

This is independent technical review evidence for the preview, not a third-party
penetration test or client acceptance. Every production client must provide those
external attestations through the `1.0.0` production release evidence gate. The
gate rejects incomplete review, acceptance, canary/rollback, storage, or
high/critical-finding evidence.