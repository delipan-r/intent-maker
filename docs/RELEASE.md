# Release Gates

## 0.9.0 Isolation Preview

The preview is releasable only when all gates pass:

- Python 3.12, 3.13, and 3.14 CI jobs pass.
- The complete unit, conformance, evaluation, migration, and E2E suites pass.
- Streamlit renders without exceptions.
- `pip check` reports no broken requirements.
- Wheel and sdist build; the wheel installs into a clean environment.
- Installed-package import and `itirf --help` smoke tests pass.
- Traceability, security, migration, developer, and SME documentation is current.
- No credentials or generated runtime review data are included in distributions.
- The wheel-content policy rejects domains, fixtures, manifests, local state,
  reviews, feedback, audit logs, and other deployment data.
- OIDC adversarial, ownership, separate-namespace, path escape, migration audit,
  and foreign-artifact tests pass.
- The independent preview security review in `docs/SECURITY_REVIEW.md` has zero
  unresolved critical, high, medium, or low repository-controlled findings.

Live OpenAI and Ollama validation is required only for a release claiming those
deployments as verified. A skipped test is not certification. Run
`tools/run_live_certification.py` in the approved environment and retain its
credential-free evidence together with the endpoint/runtime version. OpenAI is
not a verified deployment when `OPENAI_API_KEY` is unavailable; this does not
block releases that do not claim OpenAI support.

## 1.0.0 Readiness

In addition to every preview gate:

- Public contracts, artifact formats, and compatibility policy are approved.
- Independently labeled evaluation thresholds are defined and met.
- Private-pack semantic corpora meet the executable `SemanticQualityGates`:
  domain and journey accuracy, false-pass and false-review rates, confidence
  calibration, missing-journey rate, and zero journey regressions.
- Authentication, authorization, durable review storage, retention, and incident
  ownership are defined for the target deployment.
- Upgrade and rollback rehearsals succeed using production-like artifacts.
- Performance budgets are measured in the target environment.
- All supported live providers pass conformance and failure-mode tests.
- Release notes identify every breaking change and migration requirement.

Each client must complete
`docs/PRODUCTION_RELEASE_EVIDENCE.template.json` outside the source package and
pass the deployment-bound gate:

```powershell
itirf --deployment-root C:\deployments\client-a `
  validate-release-evidence client-a-release-evidence.json
```

The gate rejects missing encryption/restore evidence, incomplete canary or
rollback rehearsal, missing client acceptance, non-independent security review,
foreign client evidence, and any unresolved high or critical finding. Evidence
contains digests and attestations only; client payloads remain outside it.

## Compatibility Policy

Before `1.0.0`, minor previews may contain documented breaking security changes.
Patch releases preserve public contracts and artifact compatibility. After
`1.0.0`, breaking public-contract or artifact changes require a major release.
Domain packs, policies, providers, and manifests retain independent versions.

## Release Procedure

1. Run CI from a clean checkout and resolve every non-live skip or failure.
2. Run required live-provider gates in an approved secret-bearing environment.
3. Verify version consistency and update `CHANGELOG.md`.
4. Inspect wheel and sdist contents, then install and smoke-test the wheel.
5. Tag only the tested commit and retain CI, evaluation, and artifact evidence.