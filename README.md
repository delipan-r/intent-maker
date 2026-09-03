# IntentMaker

[![CI](https://github.com/delipan-r/intent-maker/actions/workflows/ci.yml/badge.svg)](https://github.com/delipan-r/intent-maker/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB)
![Version](https://img.shields.io/badge/version-0.9.0-087F70)
![Repository](https://img.shields.io/badge/repository-private-17212B)

IntentMaker, the **Intelligent Test Intent Resolution Framework (ITIRF)**,
converts both short natural-language test intents and fully written manual test
cases into governed structured-intent JSON. It identifies the business domain
and journey, preserves supplied procedural steps or expands approved templates,
captures entities, preconditions, and expected results, reports confidence and
ambiguity, and routes uncertain interpretations to human review instead of
silently guessing.

AI proposes meaning. Private domain packs, deterministic rules, policy checks,
and subject-matter experts decide whether that meaning is trustworthy enough
for downstream automation.

> IntentMaker `0.9.0` is a pre-1.0 project. It produces approved structured
> intent; executable Playwright or other automation-script generation is a
> future downstream integration and is not included today.

## Why IntentMaker

Automation can be technically valid while implementing the wrong business
behavior. IntentMaker introduces a controlled interpretation layer between
manual test cases and script-generation tools. It provides:

- consistent mapping from prose to configured business journeys;
- client-private vocabulary, aliases, entities, examples, and step templates;
- deterministic validation after provider extraction;
- confidence thresholds, ambiguity detection, and fail-closed review routing;
- traceable JSON with configuration, provider, policy, and decision provenance;
- authenticated review, correction, replay, evaluation, and feedback workflows.

## How It Works

```mermaid
flowchart LR
    A[Test case or prose] --> B[AI or deterministic provider]
    P[Private domain packs] --> B
    P --> C[Deterministic kernel]
    B --> C
    C --> D[Policy decision]
    D -->|Clear and confident| E[Structured-intent JSON]
    D -->|Uncertain| F[SME review]
    F --> C
```

1. A provider extracts candidate intent mode, domain, journey, action, object,
   entities, procedural details, and confidence.
2. Private domain packs constrain the allowed business vocabulary and journeys.
3. The kernel canonicalizes aliases, ranks configured candidates, detects
   ambiguity, calculates confidence, and resolves approved templates.
4. Policy returns a pass, warning, human-review requirement, or provider failure.
5. The result is exported as traceable structured-intent JSON.

Given the same extracted intent, domain packs, policy, and runtime
configuration, kernel resolution and its decision trace are deterministic.
Live model extraction can still vary by provider.

## Private Domain Packs

A domain pack is the approved business dictionary for one area such as
insurance, travel, HR, or customer management. It contains:

| File | Purpose |
| --- | --- |
| `manifest.json` | Pack identity, version, contract, priority, and aliases |
| `vocabulary.json` | Weighted terms used for domain recognition |
| `business_journeys.json` | Supported action-object journeys and entity requirements |
| `step_templates.json` | Approved steps for high-level journey expansion |
| `phrases.json` | Optional weighted business phrases |
| `entities.json` | Optional entity names, types, and descriptions |
| `fixtures.json` | Optional examples used for validation and evaluation |

Without a pack, a general-purpose model can misunderstand organization-specific
terminology or invent unsupported processes. Packs constrain interpretation to
configured values and make results testable, versioned, and reviewable.

IntentMaker also provides a private-pack authoring workflow. AI can propose
ontology candidates and templates from source documents, but proposals cannot
enter the runtime directly. SMEs curate the definition, two distinct approvals
are required, and deterministic validation plus semantic quality gates run
before publication.

## Included Domains

- `insurance`: claim submission, update, and cancellation;
- `customer-management`: customer creation, update, and deactivation;
- `travel`: flight booking, hotel booking, and booking cancellation;
- `hr`: employee onboarding, leave requests, and employee termination.

These packs are examples and starting points. Deployment-specific packs should
be reviewed against the owning organization's approved business sources.

## Requirements

- Python 3.12 or newer;
- PowerShell and POSIX shell commands are provided below;
- optional provider, authoring, documentation, and UI dependencies are installed
    through project extras;
- live OpenAI, Ollama, and GLiNER2 use must be enabled and configured separately.

## Quick Start

Create an environment, install the package, and validate a domain.

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\itirf.exe validate-domain domains/insurance
.\.venv\Scripts\python.exe app.py "Verify insurance claim submission is successful"
```

### Linux and macOS

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e .
.venv/bin/itirf validate-domain domains/insurance
.venv/bin/python app.py "Verify insurance claim submission is successful"
```

Successful validation prints JSON containing the pack identifier and version
and exits with status `0`. The deterministic example prints structured-intent
JSON and does not make a network request.

### Optional Extras

| Extra | Install when you need |
| --- | --- |
| `review-ui` | The Streamlit review application |
| `gliner2` | Local GLiNER2 extraction and model loading |
| `grammar-rewrite` | Local transformer-based grammar rewriting |
| `domain-authoring` | Source ingestion and private-pack draft authoring |
| `docs` | HTML guide and presentation generation |

Install one or more extras with `python -m pip install -e
".[review-ui,domain-authoring]"`. OpenAI and Ollama providers use runtime HTTP
configuration and do not require a project extra.

### Review UI

Install and launch the optional Streamlit application:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[review-ui]"
$env:ITIRF_DEPLOYMENT_ROOT = $PWD
$env:ITIRF_DATA_ROOT = "$PWD\.itirf"
$env:ITIRF_ENVIRONMENT = "development"
$env:ITIRF_AUTH_MODE = "development"
$env:ITIRF_DEV_SUBJECT = "developer"
$env:ITIRF_DEV_BEARER_TOKEN = "IntentMaker-local-login-token-32-chars"
.\.venv\Scripts\streamlit.exe run streamlit_app.py
```

### Log In to the UI

For local development:

1. Set `ITIRF_DEV_BEARER_TOKEN` before starting Streamlit. The value must be at
    least 32 characters. The example above uses
    `IntentMaker-local-login-token-32-chars`; choose a different private value
    for regular use.
2. Open the URL printed by Streamlit, normally <http://localhost:8501>.
3. In **Development sign in**, enter the exact value assigned to
    `ITIRF_DEV_BEARER_TOKEN`.
4. Select **Sign in**. The comparison is exact, including capitalization.

The token exists only in the environment of the process that starts Streamlit.
Do not commit a real token to this repository or reuse the example token in a
shared environment. If the token is lost, stop the UI, set a new value, and
restart it. A local authentication proxy may alternatively send the same value
in an `Authorization: Bearer <token>` header.

There is no unauthenticated fallback. In production, users sign in through the
deployment's OIDC identity provider; the proxy supplies the bearer token and
the application validates its client identity, subject, and roles. Production
does not use `ITIRF_DEV_BEARER_TOKEN` or expose the development strategy
selector. Production startup requires `ITIRF_DEPLOYMENT_ROOT`,
`ITIRF_DATA_ROOT`, `ITIRF_OIDC_ISSUER`, `ITIRF_OIDC_AUDIENCE`, and
`ITIRF_OIDC_JWKS_URL`. See [Client Isolation](docs/CLIENT_ISOLATION.md) for the
deployment and identity boundary.

## Provider Options

| Provider | Intended use | Requirement |
| --- | --- | --- |
| `mock-insurance` | Deterministic development and tests | Core installation |
| `recorded-fixture` | Replay known extraction outputs | Recorded fixture mapping |
| `gliner2` | Local constrained semantic extraction | `.[gliner2]` and model availability |
| `ollama-json` | Local HTTP JSON extraction | Running Ollama endpoint and selected model |
| `openai-json` | Cloud JSON extraction | Runtime API key and network access |

Optional providers are loaded only when selected. Provider failures are
normalized into typed authentication, rate-limit, availability, and malformed
output errors. Routine tests do not make live external calls.

## SDK Example

```python
from pathlib import Path

from itirf import ConversionStatus, IntentFrameworkBuilder, load_domain_pack
from itirf.providers import MockInsuranceProvider

root = Path.cwd()
framework = (
    IntentFrameworkBuilder()
    .with_provider(MockInsuranceProvider())
    .add_domain_pack(load_domain_pack(root / "domains" / "insurance"))
    .build()
)

result = framework.resolve("Submit an insurance claim")

print(f"status: {result.conversion_status.value}")
if result.conversion_status is ConversionStatus.PROVIDER_FAILURE:
    print(f"provider failure: {result.provider_failure}")
else:
    print(f"domain: {result.domain}")
    print(f"journey: {result.journey}")
    print(f"human review required: {result.human_review_required}")
```

This standalone builder is suitable for learning and deterministic local use.
Production integrations should use a deployment-bound manifest and verified
`ClientPrincipal`. For multi-domain, deployment-bound, request-context, and
custom-provider examples, see the [Developer Guide](docs/DEVELOPER_GUIDE.md).

## Result Statuses

| Status | Meaning | Expected action |
| --- | --- | --- |
| `PASSED` | Confidence and policy checks succeeded | Use the structured result |
| `PASSED_WITH_WARNING` | Usable result with soft findings | Use with the reported warnings |
| `NEEDS_HUMAN_REVIEW` | Ambiguity, missing detail, or confidence blocked automatic use | Review, correct, or reject |
| `PROVIDER_FAILURE` | Extraction failed with a typed provider error | Inspect retryability and provider configuration |

Every successful resolution can include domain and journey candidates, ordered
steps, entities, preconditions, expected results, confidence components,
ambiguity findings, policy reasons, suggestions, metadata, and a decision trace.

## Validation and Tests

Validate the included configuration:

```powershell
.\.venv\Scripts\itirf.exe validate-policy policies/default/policy.json
.\.venv\Scripts\itirf.exe validate-manifest frameworks/default/manifest.json
.\.venv\Scripts\itirf.exe run-fixtures domains/insurance
.\.venv\Scripts\itirf.exe evaluate domains/insurance
```

Run the complete test suite:

```powershell
$env:PYTHONPATH = "$PWD\src"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Live provider tests are opt-in through `ITIRF_RUN_LIVE_TESTS=1`; see the
[Developer Guide](docs/DEVELOPER_GUIDE.md) before enabling network calls or
model downloads. Use `ITIRF_LIVE_PROVIDERS` to select only `openai`, `ollama`,
or `gliner2`. OpenAI is skipped without `OPENAI_API_KEY` and is not considered
certified unless its credential-gated test passes; no OpenAI secret is required
for normal development or release configurations that do not claim it.

## CLI Overview

The CLI groups commands by operational purpose:

| Purpose | Commands |
| --- | --- |
| Configuration and quality | `validate-domain`, `validate-policy`, `validate-manifest`, `run-fixtures`, `evaluate` |
| Analysis and replay | `benchmark`, `replay`, `diff` |
| Operations and governance | `migrate-client-data`, `rollback-client-data`, `validate-release-evidence` |
| Private-pack lifecycle | `pack-draft-create`, `pack-draft-extract`, `pack-draft-import-proposals-json`, `pack-draft-import-definition`, `pack-draft-import-definition-json`, `pack-draft-approve`, `pack-draft-validate`, `pack-draft-status`, `pack-draft-publish`, `pack-rollback` |

Run `itirf --help` for command discovery. There is no `itirf resolve` command;
use the SDK, `app.py`, or the Streamlit application for new raw-text
resolutions. Deployment-bound operations require the roots and operator context
described in the [CLI reference](docs/DEVELOPER_GUIDE.md#12-cli-reference).

## Upcoming Automation Integration

> The APIs in this section are implemented on the unreleased development
> branch and are not part of the tagged `0.9.0` release.

The complete structured-intent JSON remains the governed audit artifact.
Downstream RAG or automation generators should consume a compact brief derived
with `create_automation_brief(result, artifact_id)`. The brief carries the
approved domain, journey, steps, entities, preconditions, expected results, and
source integrity digest without copying ranking candidates or the decision
trace. Ineligible results are rejected before generation.

The older `phase2_handoff` payload and `ready_for_rag_retrieval` field remain in
contract `1.6.0` for compatibility. New code should use the computed
`eligible_for_automation` property and the derived automation brief. The legacy
fields are planned for removal in contract `2.0.0`.

## Current Limitations

- IntentMaker does not generate executable browser or API automation scripts.
- Built-in provider capabilities currently support English input.
- Semantic accuracy depends on provider quality and domain-pack coverage.
- Private business packs require SME ownership and ongoing validation.
- Uncertain or conflicting interpretations intentionally require human review.
- Feedback remains within its client-bound deployment; there is no cross-client learning.
- SQLite is the included transactional storage baseline; other deployment
  topologies require custom storage adapters.

## Documentation

- [Developer Guide](docs/DEVELOPER_GUIDE.md): SDK, architecture, providers,
  extension points, operations, and troubleshooting.
- [SME Guide](docs/SME_GUIDE.md): domain-pack authoring, fixtures, review,
  quality gates, and escalation.
- [Client Isolation](docs/CLIENT_ISOLATION.md): identity, deployment, storage,
  and client-bound data flows.
- [Security Policy](SECURITY.md): supported security boundaries and reporting.
- [Release Guide](docs/RELEASE.md): validation and release procedures.
- [Migration Guide](docs/MIGRATIONS.md): stored-artifact migrations.
- [Traceability Matrix](docs/TRACEABILITY.md): requirements mapped to tests.
- [Changelog](CHANGELOG.md): version history.

For installation or command failures, first run `python -m pip check` and
`itirf --help`. Missing Streamlit, GLiNER2, transformer, or source-document
dependencies usually indicate that the corresponding optional extra was not
installed. Configuration and authentication failures are fail-closed; consult
the Developer Guide troubleshooting section rather than bypassing validation.

## Repository Safety

Do not commit credentials, local `.itirf` runtime state, databases, client
documents, audit/feedback data, virtual environments, model caches, or built
distributions. Provider credentials belong in runtime environment variables or
an external secret manager, never in framework manifests or domain packs.
