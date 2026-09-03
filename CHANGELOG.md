# Changelog

## Unreleased

- Added a compact, derived `AutomationBrief` contract for repository-aware RAG
  and automation generators, bound to the canonical structured-intent payload
  digest and supporting entity-value redaction.
- Added the technology-neutral `eligible_for_automation` property while
  retaining `ready_for_rag_retrieval` and `phase2_handoff` for contract 1.6
  compatibility.

## 0.9.0 - 2026-08-20

- Added fail-closed client isolation with validated principals and deployment
  bindings, required manifest client identity, client-bound runtime digests,
  request enforcement, metadata provenance, and deterministic replay binding.
- Added OIDC validation and resolver, reviewer, replayer, exporter, and migration
  role gates; removed embedded/shared domain defaults.
- Added client-owned storage, artifacts, reviews, feedback, audited migration,
  hash-chained payload-free audit logs, adversarial tests, and wheel inspection.
- Added dedicated deployment, threat model, retention, backup, offboarding,
  migration, rollback, and architectural decision documentation.
- Added configuration- and contract-bound artifact storage/export, client-bound
  observability, startup readiness, authenticated development access, automated
  backup/quarantine/canary/rollback, two-deployment E2E isolation, and the
  fail-closed 1.0 production evidence gate.

## 0.8.0 - 2026-08-20

- Added persisted human review, approved correction replay, and final exports.
- Added controlled feedback, canonical artifacts, migration, replay, and diff.
- Added CLI, Streamlit review UI, observability, and resource safeguards.
- Added Phase F E2E and migration gates, Python 3.12-3.14 CI, package smoke
  tests, traceability, security guidance, and release governance.

## 0.7.0

- Established the deterministic kernel, provider adapters, runtime composition,
  external domain packs, evaluation, and conformance foundations.