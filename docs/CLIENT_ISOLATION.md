# Dedicated-Client Isolation

## Invariants

Each production deployment serves exactly one client. The startup manifest,
verified OIDC `org_id`, deployment binding, storage namespace, records,
artifacts, metadata, replay runtime, and audit events must identify that same
client. A mismatch fails closed. Business `domain_scope` is filtering, never
authorization, and normal CLI/UI flows expose no client selector.

All domain and policy packs are private deployment inputs. Wheels contain code
only. Reviews, feedback, fixtures, source intents, artifacts, telemetry, and
learned adjustments never move between clients. Legacy data without ownership
is unusable until an operator assigns ownership through the audited migration.

## Data Flow

```mermaid
flowchart LR
    IdP[OIDC provider] -->|signed JWT| Host[Dedicated client deployment]
    Manifest[Client manifest] --> Host
    Packs[Private packs and policy] --> Host
    Host -->|verified principal| Kernel[Deterministic kernel]
    Kernel --> Store[Client storage namespace]
    Kernel --> Audit[Payload-free audit chain]
    Kernel --> Export[Client-owned artifact]
```

The host validates signature, issuer, audience, expiry, issued-at time,
`sub`, `org_id`, and non-empty `roles`. Core services receive only a verified
`ClientPrincipal`; they never trust a client identifier from request content.

## Deployment

1. Provision a separate runtime identity, network boundary, secret set, data
   root, backup target, telemetry destination, and encryption keys per client.
2. Deliver private packs outside the Python distribution and set
   `ITIRF_DEPLOYMENT_ROOT` to that deployment root.
3. Set `ITIRF_DATA_ROOT` to client-dedicated durable storage. The runtime creates
   only the manifest-bound namespace below it.
4. Configure `ITIRF_OIDC_ISSUER`, `ITIRF_OIDC_AUDIENCE`, and
   `ITIRF_OIDC_JWKS_URL`. Development authentication is prohibited in production.
5. Grant the minimum roles: `resolver`, `reviewer`, `replayer`, `exporter`, and
   `migration-admin` only where needed.

`SqliteClientStore` is the transactional single-instance baseline for reviews,
feedback, and audit. Use encrypted client-dedicated volumes, restricted backups,
and one application writer deployment. High-availability or multi-instance
deployments must provide a managed transactional adapter retaining the same
client-bound contracts. JSON repositories remain local-development adapters.

Production startup validates manifest composition, writable client and artifact
stores, OIDC configuration, and a non-empty JWKS. Development mode requires
`ITIRF_ENVIRONMENT=development`, an explicit subject, and a 32+ character bearer
token supplied through an authentication proxy. A mode flag alone grants no access.

## Storage And Lifecycle

Backups must preserve client separation and encryption-key ownership. Test
restore into an isolated environment and verify record ownership and audit hash
chains before use. Define per-client retention for source intents, reviews,
feedback, exports, audit logs, and backups. Offboarding disables identity access,
stops ingestion, exports approved records if contractually required, destroys
active and backup data after retention, revokes keys, and retains only permitted
payload-free deletion evidence.

## Threat Model

Primary threats are forged or confused-deputy identity, path/symlink escape,
crafted artifact ownership, identifier probing, cross-client storage reuse,
private pack inclusion in packages, sensitive telemetry, and unauthorized
replay/export. Controls include cryptographic OIDC validation, immutable startup
binding, role gates, path-safe identifiers plus resolved containment checks,
ownership checks before payload decoding, code-only wheel inspection, payload-free
events, and separate deployment resources.

Artifact SHA-256 digests and audit hash chains detect modification; they are not
digital signatures. Use platform signing/KMS controls where non-repudiation is
required. Error responses at external boundaries should remain uniform, and
operators must investigate authorization failures without exposing identifiers.

## Architectural Decisions

- **ADR-001 Dedicated deployment:** one client per process and deployment is the
  primary boundary; in-process checks provide defense in depth.
- **ADR-002 Private packs:** no domain, policy, fixture, or client manifest is
  embedded in the distributable package.
- **ADR-003 Fail-closed migration:** ownership is assigned explicitly, never
  inferred. Foreign or mixed ownership aborts the migration.
- **ADR-004 No cross-client learning:** feedback and model/domain adjustments
  remain in the owning deployment and cannot be aggregated across clients.

## Incident Response

On suspected isolation failure, stop affected deployments, revoke credentials,
preserve payload-free audit and platform logs, identify client-specific storage
and export impact, rotate keys, restore from verified isolated backups, and notify
only through the approved incident process. Never move client payloads into a
shared investigation environment.