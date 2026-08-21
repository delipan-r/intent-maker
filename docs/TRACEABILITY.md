# Requirements Traceability

This matrix maps release requirements to their primary implementation and
executable evidence. CI runs all listed tests on Python 3.12 through 3.14.

| ID | Requirement | Implementation | Evidence |
| --- | --- | --- | --- |
| DET-01 | Deterministic ranking, policy, ambiguity, and expansion | `src/itirf/pipeline.py`, `src/itirf/kernel/` | `test_pipeline`, `test_policy`, `test_phase1_acceptance` |
| CFG-01 | Strict, versioned, immutable runtime composition | `configuration.py`, `composition.py` | `test_configuration`, `test_composition` |
| PRV-01 | Provider-neutral extraction with typed failures | `ports/`, `adapters/` | `test_provider_conformance`, `test_provider_network` |
| DOM-01 | External versioned domain packs | `domains/` | `test_expanded_evaluation`, `test_phase2_evaluation` |
| REV-01 | Audited review, corrections, and re-resolution | `review/service.py`, `adapters/review_repository.py` | `test_review`, `test_phase_f_end_to_end` |
| FDB-01 | Bounded feedback cannot bypass hard ambiguity | `feedback.py`, `pipeline.py` | `test_feedback` |
| ART-01 | Versioned, integrity-protected artifacts | `serialization.py` | `test_serialization` |
| RPL-01 | Deterministic replay and semantic diff | `replay.py`, `serialization.py` | `test_replay`, `test_serialization` |
| OPS-01 | CLI, UI, observability, and input safeguards | `cli.py`, `streamlit_app.py`, `observability.py` | `test_cli`, `test_observability`, CI UI render |
| REL-01 | Supported Python matrix and package installation | `.github/workflows/ci.yml` | CI `test` and `package-smoke` jobs |
| ISO-01 | Client-bound manifests, runtime digests, requests, replay, and metadata | `contracts.py`, `composition.py`, `framework.py`, `replay.py` | `test_contracts`, `test_composition`, `test_replay` |
| ISO-02 | Client-owned storage, records, artifacts, feedback, and migration | `storage.py`, `serialization.py`, `review_repository.py`, `feedback.py` | `test_storage`, `test_isolation`, `test_serialization`, `test_cli` |
| IAM-01 | Verified OIDC identity and least-privilege roles | `auth.py`, `framework.py`, `review/service.py` | `test_auth`, `test_composition`, `test_review` |
| AUD-01 | Payload-free, client-bound, hash-chained audit records | `audit.py`, `review/service.py`, `cli.py` | `test_audit`, `test_cli` |
| PKG-01 | Distributions contain code, not private deployment data | `tools/check_distribution.py`, `.github/workflows/ci.yml` | `test_distribution`, CI `package-smoke` |
| STO-01 | Transactional, process-safe client review, feedback, and audit storage | `sqlite_storage.py`, `storage.py` | `test_sqlite_storage`, CI UI render |
| ART-02 | Deployment-owned artifact storage and configuration-bound export | `artifact_store.py`, `exporting.py` | `test_artifact_store`, `test_exporting`, `test_isolation_e2e` |
| MIG-01 | Backup, quarantine, canary, rollback, and audited ownership migration | `migration.py`, `cli.py` | `test_cli`, `test_isolation_e2e` |
| GOV-01 | Production evidence blocks unresolved isolation risk before 1.0 | `governance.py`, `docs/PRODUCTION_RELEASE_EVIDENCE.template.json` | `test_governance` |
| SEC-01 | Independent preview isolation review has no unresolved findings | `docs/SECURITY_REVIEW.md` | two read-only remediation reviews and final gate review |

Any change to a requirement, public contract, or release gate must update this
matrix and its linked evidence in the same change.