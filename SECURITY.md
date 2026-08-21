# Security Policy

## Supported Versions

Security fixes are provided for the latest minor release. The `0.9.x` preview
line is supported until `1.0.0`; pre-`0.9.0` versions are unsupported.

## Reporting

Do not open public issues containing credentials, source intents, entities, or
review artifacts. Report vulnerabilities privately to the repository owner and
include the affected version, reproduction steps, impact, and configuration
digest. Remove secrets and personal data from all evidence.

## Threat Boundaries

Production uses one dedicated deployment per client. See
`docs/CLIENT_ISOLATION.md` for identity, storage, lifecycle, and incident controls.

- Provider output, user text, packs, policies, manifests, and imported artifacts
  are untrusted inputs and must pass existing schema and policy validation.
- Credentials are runtime-only and must never enter manifests, traces, events,
  review records, fixtures, or exported artifacts.
- Hard ambiguity and handoff eligibility are deterministic policy decisions;
  providers, feedback, and reviewers cannot bypass them silently.
- Artifact integrity digests detect accidental or unauthorized payload changes;
  they are not signatures and do not establish author identity.
- JSON review, feedback, and audit repositories are local-development adapters,
  not production durable storage.
- SQLite is the durable single-instance baseline and requires encrypted,
  client-dedicated storage and backups. It is not a shared multi-client database.
- Streamlit has no unauthenticated mode. Development access requires an explicit
  development environment and a verified 32+ character bearer token; production
  always uses validated OIDC and startup JWKS readiness.
- Redaction removes defined sensitive fields only. Deployers must validate it
  against their data classification and retention requirements.

## Release Security Gate

A release fails if dependency checks, malformed-input tests, credential
separation, redaction tests, artifact-integrity tests, or hard-ambiguity tests
fail. See `docs/RELEASE.md` for the complete gate.