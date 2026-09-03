# IntentMaker Developer Guide

This guide explains how to install, integrate, operate, extend, and test the
Intelligent Test Intent Resolution Framework (ITIRF). It applies to ITIRF
`0.9.0` and Python 3.12 or newer.

For domain-pack authoring and review procedures, see the
[SME Guide](SME_GUIDE.md).

<div class="callout callout--output">
    <strong>Single-output contract</strong>
    <p>The UI produces one downloadable artifact: <code>structured-intent JSON</code>. Downstream eligibility is included inside that artifact, not exported as a second file.</p>
</div>

## Problem Statement

Multiple delivery teams in a QE services company are independently pursuing
automation-script generation from manual test cases. The implementations may
serve different clients, but they repeatedly solve the same preliminary
problems: interpreting inconsistent prose, identifying business intent,
resolving domain terminology, detecting missing information, and deciding
whether the test is sufficiently clear to automate. Rebuilding those controls
for every client increases cost, produces inconsistent outcomes, and makes
quality governance difficult to scale.

Playwright 1.56 and later provide agent modes that make generating executable
scripts increasingly accessible. This reduces the value of building another
standalone script generator, but it does not establish whether the source test
case is correct, complete, unambiguous, or aligned with the client's business
process. A generated script can be syntactically valid while automating the
wrong behavior.

The product opportunity is therefore the governed stage before script
generation. ITIRF accepts either a concise natural-language intent or an entire
manual test case containing preconditions, actions, data, and expected outcomes.
Natural Language Processing (NLP) proposes structure; private client knowledge,
deterministic rules, policy checks, and SME review determine whether that
structure is trustworthy enough for downstream automation.

## Solution

ITIRF is a reusable, client-isolated QE product that separates business-intent
resolution from test-script generation. A provider extracts candidate action,
object, mode, entities, procedural details, and confidence. The deterministic
kernel normalizes those candidates, ranks only the deployment's private domains
and journeys, applies ambiguity and confidence policy, and expands approved
business templates. When evidence is insufficient, the result is held for an
authenticated SME to approve, correct, or reject.

Approved corrections never overwrite the original result. ITIRF re-runs the
governed resolution and stores a separate final result. It then exports
one client-, configuration-, and contract-bound structured-intent JSON artifact.
This canonical JSON includes any eligible downstream handoff data and is the
stable boundary for automation.

This division gives every delivery team the same governed pre-generation
workflow while allowing each client to retain private domains, vocabulary,
journeys, policies, reviews, and artifacts. A future adapter can supply the
approved structured-intent JSON to Playwright agent workflows without moving
client interpretation and approval logic into the script generator.

| Responsibility | ITIRF | Playwright agent workflow |
| --- | --- | --- |
| Interpret manual test-case language | Yes | Consumes the approved interpretation. |
| Apply client-private domain knowledge | Yes | No. |
| Detect ambiguity and missing business detail | Yes | Not the governed source of truth. |
| Support SME correction and approval | Yes | No. |
| Produce traceable structured-intent JSON | Yes | Consumes it. |
| Generate executable browser automation | Future adapter boundary only | Yes. |

## High-Level Architecture

```text
Short intent or complete natural-language test case
             |
             v
         NLP extraction provider
             |
             v
     Deterministic ITIRF kernel + private client packs
     normalize -> rank -> policy -> expand
             |
          +----------+----------+
          |                     |
          v                     v
       Accepted result     Authenticated SME review
                    |
             approve / correct / reject
                    |
                    v
             deterministic re-resolution
          +---------------------+
          |
          v
    Structured-intent JSON
  (includes downstream eligibility data)
          |
          v
 Future Playwright 1.56+ agent adapter -> executable test script
```

OIDC identity and roles protect resolution, review, replay, and export. The
deployment manifest selects exact private pack and policy versions. Isolated
review, feedback, artifact, and audit stores retain the client boundary through
the workflow. Playwright 1.56+ agent-assisted script generation is a future
downstream integration; it is not implemented by ITIRF `0.9.0`.

<div class="callout callout--future">
    <strong>Future automation boundary</strong>
    <p>Playwright 1.56+ agent-assisted generation is intentionally downstream. ITIRF ensures that teams supply approved business meaning and one governed JSON contract before executable automation is generated.</p>
</div>

## UI Correction and JSON Use Cases

The UI uses guided controls rather than a raw JSON editor. Corrections are
recorded as review evidence, then JSON is regenerated only after approved
re-resolution. The original input, result, and history remain immutable.

| Use case | SME action | Result |
| --- | --- | --- |
| Clear accepted result | Inspect status, domain, journey, confidence, warnings, and steps. | No review case is created. |
| Review with no correction | Confirm the proposed meaning against an approved source, record a reason, and approve. | The unchanged intent can be re-resolved and stored separately. |
| Incorrect or unclear source wording | Correct the source text from the approved requirement or test case. | The provider extracts the corrected wording again. |
| Missing or wrong domain | Select an available domain confirmed by the approved process source and private manifest. | Re-resolution is restricted to that configured domain. |
| Missing or wrong journey | Select a journey configured for the chosen domain. | Its approved action, object, and template semantics are applied. |
| Wrong business action | Enter the normalized action from the journey definition or approved alias. | The corrected action participates in deterministic journey ranking. |
| Wrong business object | Enter the approved object from the journey, vocabulary, or phrase definition. | The corrected object participates in domain and journey matching. |
| Missing or wrong expected outcome | Enter the outcome from acceptance criteria or the test-management record. | The outcome is retained in the final governed intent. |
| Several related errors | Enter all supported corrections before approval. | Corrections are applied together in a stable order and audited together. |
| Requirement is invalid or authority conflicts | Enter a rejection reason and reject. | No corrected final JSON is produced. |
| Correction cannot resolve safely | Keep the original case and escalate; do not force approval. | Failed or ineligible re-resolution does not replace the original result. |
| Corrected result is eligible | Inspect final domain, journey, status, and ordered steps. | Export the single structured-intent JSON artifact. |
| Work is complete | Archive an approved, resolved, or rejected case. | History remains available under the client-bound retention policy. |

Domain and journey controls list only values configured in the current private
deployment. Source text, business action, business object, and expected outcome
are guided text fields; a blank optional correction means "no correction," not
"delete this field." Confidence, suggestions, and traces help diagnose a case
but are not authoritative business sources.

## 1. What ITIRF Does

ITIRF converts natural-language test intents into deterministic,
policy-governed `StructuredIntent` results. A resolution can identify:

- a business domain and journey;
- ordered procedural steps;
- typed entities, preconditions, and expected results;
- confidence scores and ambiguity findings;
- evidence-backed suggestions and an ordered decision trace;
- whether the result can proceed or requires human review.

The runtime separates probabilistic extraction from deterministic ranking,
policy decisions, and step expansion:

```text
source text
  -> provider extraction
  -> normalization and validation
  -> domain ranking
  -> journey ranking
  -> ambiguity and policy decision
  -> procedural expansion
  -> StructuredIntent
```

Given the same extracted intent, domain packs, policy, and runtime
configuration, deterministic stages produce the same result and trace.

## 2. Installation

From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e .
```

Optional extras are installed only when needed:

```powershell
# Streamlit review application
.\.venv\Scripts\python.exe -m pip install -e ".[review-ui]"

# Local GLiNER2 inference
.\.venv\Scripts\python.exe -m pip install -e ".[gliner2]"
```

Confirm the package and CLI:

```powershell
.\.venv\Scripts\python.exe -c "import itirf; print(itirf.__version__)"
.\.venv\Scripts\itirf.exe --help
```

When the package is not installed, commands can run from source:

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m itirf.cli --help
```

## 3. Five-Minute SDK Quick Start

Load composition from an operator-controlled deployment root. The manifest
binds one client and names exact private pack and policy versions:

```python
from pathlib import Path

from itirf import ClientPrincipal
from itirf.cli import load_deployment_bundle

deployment_root = Path(r"C:\deployments\client-a")
bundle = load_deployment_bundle(deployment_root)
principal = ClientPrincipal(
    client_identifier=bundle.manifest.client_identifier,
    subject="verified-user-id",
    roles=("resolver",),
    issuer="https://identity.example.com",
)
framework = bundle.build_framework()

result = framework.resolve(
    "Verify a configured business journey",
    principal=principal,
)

print(result.conversion_status.value)
print(result.domain, result.journey)
for step in result.steps:
    print(step.intent, step.target)
```

`IntentFramework` is immutable after construction and can be shared between
concurrent callers. Do not mutate or concurrently share a builder while it is
being configured. In production, construct `ClientPrincipal` only from the
validated OIDC path; never trust identity or roles supplied in request content.

## 4. Requests and Correlation Context

Use `resolve()` for ordinary calls:

```python
result = framework.resolve(
    "Submit a configured business request",
    principal=principal,
    domain_scope=("configured-domain",),
    language="en",
)
```

Use `resolve_request()` when the caller needs correlation metadata:

```python
from itirf import ResolutionContext, ResolutionRequest

request = ResolutionRequest(
    source_text="Submit a configured business request",
    domain_scope=("configured-domain",),
    language="en",
    context=ResolutionContext(
        request_id="request-123",
        correlation_id="correlation-456",
        client_identifier=bundle.manifest.client_identifier,
        caller_metadata=(("channel", "test-authoring"),),
    ),
)
result = framework.resolve_request(request, principal=principal)
```

The context client may be empty or equal to the deployment client; any request
body override is rejected. `domain_scope` filters configured business domains.
It does not grant client access and must never be used as authorization.

The default maximum source length is 100,000 characters. Configure a lower
boundary during construction when required:

```python
framework = (
    IntentFrameworkBuilder()
    .with_provider(MockInsuranceProvider())
    .add_domain_pack(load_domain_pack("domains/insurance"))
    .with_max_input_length(10_000)
    .build()
)
```

An unknown domain in `domain_scope`, an unsupported language, or an oversized
input raises an exception instead of silently changing the request.

## 5. Handling Resolution Results

Always branch on `conversion_status` before consuming a result:

```python
from itirf import ConversionStatus

match result.conversion_status:
    case ConversionStatus.PASSED:
        execute(result.steps)
    case ConversionStatus.PASSED_WITH_WARNING:
        log_warnings(result.ambiguity_findings)
        execute(result.steps)
    case ConversionStatus.NEEDS_HUMAN_REVIEW:
        enqueue_review(result)
    case ConversionStatus.PROVIDER_FAILURE:
        handle_provider_failure(result.provider_failure)
```

The statuses mean:

| Status | Meaning | Caller action |
| --- | --- | --- |
| `PASSED` | Policy accepted the resolved intent. | Consume the selected journey and steps. |
| `PASSED_WITH_WARNING` | Policy accepted the result with soft findings. | Continue only if the caller accepts the warnings. |
| `NEEDS_HUMAN_REVIEW` | Confidence, floors, or hard ambiguities blocked automatic use. | Create a review case or request more detail. |
| `PROVIDER_FAILURE` | Extraction failed and a typed failure was returned. | Inspect `provider_failure.retryable` before retrying. |

Important `StructuredIntent` fields include:

| Field | Purpose |
| --- | --- |
| `source_text` | Original caller input. Treat it as potentially sensitive. |
| `domain`, `journey` | Selected identifiers, or `None` when no safe selection exists. |
| `steps` | Ordered `IntentStep` records for the resolved journey. |
| `entities` | Typed values extracted by the provider. |
| `confidence` | Extraction, domain, journey, and overall scores. |
| `ambiguities` | Compatibility list of ambiguity codes. |
| `ambiguity_findings` | Findings with severity, message, and evidence. |
| `suggestions` | Ranked alternatives for missing or uncertain fields. |
| `trace` | Ordered rule outcomes and evidence for audit or diagnosis. |
| `metadata` | Framework, provider, domain, policy, contract, and digest provenance. |
| `eligible_for_automation` | Computed, technology-neutral downstream eligibility property. |
| `ready_for_rag_retrieval` | Serialized compatibility field underlying `eligible_for_automation`; planned for removal in contract 2.0. |
| `phase2_handoff` | Deprecated nested compatibility data; planned for removal in contract 2.0. |
| `provider_failure` | Typed provider failure details when extraction failed. |

Do not treat the overall confidence score as the only acceptance rule. Policy
component floors and hard ambiguities can require review even when a weighted
score appears high.

## 6. Framework Construction

### 6.1 Builder methods

`IntentFrameworkBuilder` supports:

| Method | Purpose |
| --- | --- |
| `with_provider(provider)` | Set a concrete extraction provider. |
| `with_provider_registry(registry)` | Set a provider registry before selecting by name. |
| `with_provider_name(name, **configuration)` | Instantiate a registered provider. |
| `add_domain_pack(pack)` | Add a unique domain pack. At least one is required. |
| `with_policy(policy)` | Replace the default `DecisionPolicy`. |
| `with_feedback_source(source)` | Apply stored domain or journey adjustments during ranking. |
| `with_configuration_digest(digest)` | Attach a lowercase SHA-256 configuration digest. |
| `with_client_identifier(identifier)` | Bind an ad hoc framework to one deployment client. |
| `with_event_sink(sink)` | Receive structured lifecycle events. |
| `with_max_input_length(maximum)` | Set the positive source-text limit. |
| `build()` | Validate compatibility and return an immutable framework. |

Build fails when no provider or domain is configured, when a domain identifier
is duplicated, or when provider capabilities do not support the current
contract and structured output.

### 6.2 Private multi-domain construction

For ad hoc composition, add several packs to one builder. For reproducible
runtime composition, use exact component references in a framework manifest:

```python
from itirf import (
    DomainPackRegistry,
    PolicyRegistry,
    compile_runtime_bundle,
    load_domain_pack,
    load_framework_manifest,
    load_policy_pack,
)
from itirf.adapters import create_default_provider_registry

deployment_root = Path(r"C:\deployments\client-a")
manifest = load_framework_manifest(deployment_root / "frameworks/default/manifest.json")
domains = DomainPackRegistry()
for reference in manifest.domain_packs:
    domains.register(load_domain_pack(deployment_root / "domains" / reference.identifier))

policies = PolicyRegistry().register(
    load_policy_pack(deployment_root / "policies" / manifest.policy.identifier / "policy.json")
)

bundle = compile_runtime_bundle(
    manifest,
    create_default_provider_registry(),
    domains,
    policies,
)
framework = bundle.build_framework()
```

Prefer `load_deployment_bundle()` because it additionally constrains component
paths to the deployment's exact `domains` and `policies` roots. Manifest
compilation resolves exact identifiers and versions, verifies the contract,
constructs the provider, and produces a stable digest that includes client
identity. Credentials are rejected in manifests and must be runtime secrets.

Use `domain_scope` when the caller knows the relevant configured business
domains. It reduces ambiguity only; `ClientPrincipal` and `DeploymentBinding`
provide authorization and client isolation.

## 7. Configuration Packs

All JSON loaders reject duplicate keys, invalid JSON, and unknown fields.
Failures raise `PackCompileError` and include the relevant path.

### 7.1 Domain packs

A domain directory contains four required files and three optional files:

```text
domains/<identifier>/
  manifest.json             required
  vocabulary.json           required
  business_journeys.json    required
  step_templates.json       required
  phrases.json              optional
  entities.json             optional
  fixtures.json             optional
```

Domain packs, policies, fixtures, and manifests are private deployment inputs.
They are not embedded in the Python wheel and must not be shared between client
deployment roots.

Use `load_domain_pack(path)` to compile and validate the directory before
constructing a framework. Validation covers supported contract versions,
weights, aliases, journey identifiers and priorities, searchable business
objects, entity references, template references and cycles, and fixture
fields. The resulting pack has a canonical content digest.

See the [SME Guide](SME_GUIDE.md) for the field-level schema and authoring
workflow.

### 7.2 Policy packs

`load_policy_pack(path)` accepts fields defined by `DecisionPolicy`, including:

- extraction, domain, and journey weights;
- review and pass thresholds;
- component floors;
- the domain candidate margin;
- suggestion limits and floors;
- ambiguity severity mappings;
- detailed and mixed mode requirements;
- minimum and maximum feedback adjustments.

The default policy uses weights `0.4`, `0.3`, and `0.3`, a review threshold of
`0.8`, a pass threshold of `0.9`, and component floors of `0.7`. Treat those as
the defaults in this repository, not universal calibration targets.

### 7.3 Framework manifests

`load_framework_manifest(path)` validates a declarative runtime composition:

```json
{
  "identifier": "default",
    "client_identifier": "client-a",
  "version": "1.0.0",
  "contract_version": "1.6.0",
  "provider": {
    "name": "mock-insurance",
    "configuration": {}
  },
  "domain_packs": [
    {"identifier": "insurance", "version": "1.1.0"}
  ],
  "policy": {"identifier": "default", "version": "1.1.0"}
}
```

The client identifier is required and contributes to the configuration digest.
A manifest must not contain passwords, tokens, secrets, or API keys.

## 8. Providers

The default registry reports its installed registrations with `available()`:

| Provider | Intended use | Required runtime configuration |
| --- | --- | --- |
| `mock-insurance` | Deterministic development and tests. | None |
| `recorded-fixture` | Replay known extraction outputs. | `fixtures` |
| `openai-json` | Cloud JSON extraction. | `api_key` |
| `ollama-json` | Local Ollama JSON extraction. | None; model/server options are adapter-specific. |
| `gliner2` | Local GLiNER2 extraction. | Optional package and model availability. |

Providers other than the mock are lazy-loaded. Selecting a missing optional
dependency raises `ProviderUnavailableError`; omitting required configuration
raises `ProviderConfigurationError`.

Example registry selection:

```python
import os

from itirf import IntentFrameworkBuilder, load_domain_pack
from itirf.adapters import create_default_provider_registry

framework = (
    IntentFrameworkBuilder()
    .with_provider_registry(create_default_provider_registry())
    .with_provider_name("openai-json", api_key=os.environ["OPENAI_API_KEY"])
    .add_domain_pack(load_domain_pack("domains/insurance"))
    .build()
)
```

Never put credentials in source-controlled JSON or examples. External calls
can incur cost and should be explicitly enabled in tests.

### 8.1 Custom provider

A provider implements the `IntentProvider` protocol: expose
`ProviderCapabilities` and return a validated `ExtractedIntent` from
`extract(text)`.

```python
from itirf import ExtractedIntent, IntentMode, ProviderCapabilities


class CompanyProvider:
    capabilities = ProviderCapabilities(
        name="company-json",
        version="1.0.0",
        supported_modes=frozenset(IntentMode),
        supported_languages=frozenset({"en"}),
        confidence_semantics="calibrated_probability",
    )

    def extract(self, text: str) -> ExtractedIntent:
        payload = call_company_service(text)
        return ExtractedIntent(
            source_text=text,
            intent_mode=IntentMode(payload["intent_mode"]),
            business_action=payload.get("business_action"),
            business_object=payload.get("business_object"),
            confidence=payload.get("confidence"),
        )
```

Register the factory with matching capability and registration names:

```python
from itirf.adapters.provider_registry import DefaultProviderRegistry

registry = DefaultProviderRegistry().register(
    "company-json",
    lambda **configuration: CompanyProvider(**configuration),
    CompanyProvider.capabilities,
)
```

Normalize transport and response failures to the typed provider exceptions
from `itirf.ports`, such as authentication, rate-limit, unavailable, and
malformed-output errors. Use `RetryingIntentProvider` when retries are needed;
it retries typed retryable failures rather than all exceptions.

## 9. Review and Feedback

`ReviewService` accepts only `NEEDS_HUMAN_REVIEW` results and derives every
actor from a verified principal. Use `ClientStorageFactory` so callers cannot
choose arbitrary repository paths:

```python
from itirf import ClientStorageFactory, DeploymentBinding
from itirf.review import ReviewService

binding = DeploymentBinding(
    bundle.manifest.client_identifier,
    bundle.manifest.client_identifier,
    bundle.manifest.content_digest,
)
storage = ClientStorageFactory(r"D:\itirf-data", binding)
repository = storage.sqlite_store(bundle.manifest.contract_version)
service = ReviewService(
    repository,
    bundle.manifest.client_identifier,
    reviewer_principal,
    audit_sink=repository,
)
case = service.create(result)
```

The lifecycle is:

```text
PENDING -> APPROVED -> ARCHIVED
    |          \-> RESOLVED -> ARCHIVED
    \-> REJECTED ------------> ARCHIVED
```

Approval may record advisory corrections. It does not mutate the original
`StructuredIntent`. `resolve_approved()` can explicitly replay approved
corrections through a `RuntimeBundle` and stores a separate final result when
the corrected resolution becomes retrieval-eligible.

Feedback publication is also explicit and requires an approved case:

```python
from itirf import FeedbackAdjustment

approved_case = service.approve(
    case.identifier,
    reason="Confirmed the configured domain and journey",
)
adjustment = FeedbackAdjustment(
    identifier="feedback-001",
    client_identifier=bundle.manifest.client_identifier,
    target_type="domain",
    target_identifier="configured-domain",
    value=0.05,
    source_decision=approved_case.identifier,
    provenance=reviewer_principal.subject,
)
service.publish_feedback(approved_case.identifier, (adjustment,), repository)
```

The adjustment value must be in `[-1, 1]`; policy bounds clamp the amount
applied during ranking. A feedback identifier is idempotent only when the
entire adjustment is identical. Feedback does not override baseline hard
ambiguities.

Feedback remains inside the deployment-bound store; shared feedback pools are
prohibited. The Streamlit application supports resolve, approve or reject,
apply corrections and re-resolve, inspect final steps, export JSON, and archive.
It does not publish feedback automatically.

## 10. Serialization, Replay, and Diff

Canonical artifact envelopes include client ownership, artifact and contract
versions, configuration provenance, and an integrity digest. Export through
`ArtifactExportService`, which requires an `exporter` principal and matching
client/configuration-bound artifact store:

```python
from itirf import ArtifactExportService

artifact_store = storage.artifact_store(
    bundle.configuration_digest,
    bundle.manifest.contract_version,
)
exports = ArtifactExportService(
    bundle.manifest.client_identifier,
    bundle.configuration_digest,
    exporter_principal,
    artifact_store,
    repository,
)
full_json = exports.export_structured_intent("case-123-result", result)
```

The structured-intent artifact is the canonical governed record. Build a
compact, non-persisted automation brief when handing an eligible result to a
repository-aware retriever or automation generator:

```python
from dataclasses import asdict
import json

from itirf import create_automation_brief

brief = create_automation_brief(
    result,
    "case-123-result",
    redact_entity_values=True,
)
generator_payload = json.dumps(asdict(brief), indent=2)
```

The brief contains only the source artifact identifier and integrity digest,
contract and configuration binding, domain, journey, steps, entities,
preconditions, expected results, and warnings. It deliberately excludes source
text, candidates, confidence calculations, decision traces, and the legacy
`phase2_handoff`. The source digest equals the integrity digest of the canonical
unredacted structured-intent payload, allowing generated code and validation
evidence to be traced back to the exact governed input.

`create_automation_brief` rejects results that are not eligible for automation.
Entity values are included by default; use `redact_entity_values=True` whenever
the downstream generator does not require those values or its data policy does
not permit them.

Standalone `phase2_handoff` serialization remains readable for compatibility
but is deprecated. New integrations must export one structured-intent artifact
and derive an automation brief at the consumer boundary.

Use redaction before exporting artifacts outside the source system. Redaction
removes source text and entity or evidence values; confirm the resulting
artifact against the receiving system's data policy.

Deterministic replay starts from a stored `ExtractedIntent`, not raw text:

```python
from itirf import replay_extraction

replayed = replay_extraction(
    bundle,
    extracted_intent,
    replayer_principal,
    domain_scope=("configured-domain",),
)
```

Deserialization and replay require the expected client, configuration digest,
and contract version. Those checks occur before payload decoding; do not decode
an envelope first and attempt to authorize it afterward.

Use `semantic_diff(left, right)` or `itirf diff` to compare decoded JSON
documents by changed field path.

## 11. Observability

Attach an event sink when constructing the framework:

```python
from itirf import ClientEventSink, InMemoryEventSink

events = InMemoryEventSink()
client_events = ClientEventSink(bundle.manifest.client_identifier, events)
framework = (
    IntentFrameworkBuilder()
    .with_provider(MockInsuranceProvider())
    .add_domain_pack(load_domain_pack("domains/insurance"))
    .with_client_identifier(bundle.manifest.client_identifier)
    .with_event_sink(client_events)
    .build()
)
```

The framework emits:

| Event | Attributes |
| --- | --- |
| `resolution.started` | Present request and correlation identifiers. |
| `resolution.completed` | Identifiers plus conversion status. |
| `resolution.failed` | Identifiers plus exception type. |

Event attributes use a strict allowlist and must include exactly one matching
client identifier. Source text and other sensitive payloads are rejected.
Route each deployment to its own telemetry destination.

## 12. CLI Reference

Install the package to expose `itirf`, or replace `itirf` with
`python -m itirf.cli` while working from source.

| Command | Purpose |
| --- | --- |
| `itirf validate-domain PATH` | Compile a domain pack and print identity/version JSON. |
| `itirf validate-policy PATH` | Compile a policy pack. |
| `itirf validate-manifest PATH` | Compile a framework manifest. |
| `itirf run-fixtures DOMAIN` | Evaluate a domain's fixture extraction and expected journeys. |
| `itirf evaluate DOMAIN` | Currently runs the same fixture evaluation path as `run-fixtures`. |
| `itirf benchmark TEXT [--iterations N] [--concurrency N]` | Benchmark the deployment-bound runtime bundle. |
| `itirf replay FILE [--domain-scope DOMAIN]...` | Replay a canonical `extracted_intent` artifact. |
| `itirf diff LEFT RIGHT` | Produce semantic differences between two JSON files. |
| `itirf migrate-client-data KIND SOURCE DESTINATION --client-id ID` | Dry-run or apply explicit client ownership migration. |
| `itirf rollback-client-data REPORT --client-id ID` | Verify and roll back an applied client migration. |
| `itirf validate-release-evidence FILE` | Enforce the per-client 1.0 production evidence gate. |
| `itirf pack-draft-create ID PACK SOURCES...` | Ingest client source material into an isolated pack draft. |
| `itirf pack-draft-extract ID BOOTSTRAP [--model MODEL]` | Extract constrained GLiNER2 candidates using a published pack as the allowed ontology. |
| `itirf pack-draft-import-proposals-json ID FILE` | Validate recorded AI proposals and exact evidence quotes against ingested sections. |
| `itirf pack-draft-import-definition ID DOMAIN VERSION` | Use an existing validated domain pack as the reviewed definition. |
| `itirf pack-draft-import-definition-json ID FILE` | Apply one SME-reviewed definition JSON artifact. |
| `itirf pack-draft-approve ID` | Attest to the current immutable revision; a distinct subject must approve second. |
| `itirf pack-draft-validate ID OUTPUT` | Deterministically compile and reload the twice-approved definition. |
| `itirf pack-draft-status [ID]` | Show client-bound draft state, source/candidate counts, and approvers. |
| `itirf pack-draft-publish ID EVALUATION CHECKPOINT` | Enforce semantic gates and publish an exact version with release evidence. |
| `itirf pack-rollback PACK VERSION` | Atomically reactivate a previously validated exact version. |

Commands print machine-readable JSON to standard output. Validation or runtime
errors are printed as JSON to standard error and return exit code `2`.

There is no `itirf resolve` command. Use the SDK, `app.py`, or the Streamlit
application for new raw-text resolutions. `evaluate` does not accept a policy
option in version `0.9.0`.

Examples:

```powershell
$env:ITIRF_DEPLOYMENT_ROOT = "C:\deployments\client-a"
$env:ITIRF_DATA_ROOT = "D:\itirf-data"
$env:ITIRF_OPERATOR_SUBJECT = "operator-123"
itirf validate-domain C:\deployments\client-a\domains\configured-domain
itirf validate-manifest C:\deployments\client-a\frameworks\default\manifest.json
itirf benchmark "Verify a configured journey" --iterations 100 --concurrency 16
itirf replay extraction.json --domain-scope configured-domain
itirf diff previous.json current.json
itirf pack-draft-create draft-1 insurance requirements.md glossary.csv
itirf pack-draft-import-proposals-json draft-1 ai-proposals.json
itirf pack-draft-import-definition-json draft-1 reviewed-definition.json
itirf pack-draft-approve draft-1
itirf pack-draft-validate draft-1 D:\itirf-data\compiled\draft-1
```

Benchmark, replay, migration, release-evidence, and Streamlit operations load
only the operator-selected deployment root. Replay additionally requires the
data root and writes a client-owned audit event. CLI tenant/client selection is
not available; migration's `--client-id` must equal the manifest binding.

## 13. Review Application

Start the local UI from the repository root:

```powershell
python -m pip install -e ".[review-ui]"
$env:ITIRF_DEPLOYMENT_ROOT = "C:\deployments\client-a"
$env:ITIRF_DATA_ROOT = "D:\itirf-data"
$env:ITIRF_OIDC_ISSUER = "https://identity.example.com"
$env:ITIRF_OIDC_AUDIENCE = "itirf-client-a"
$env:ITIRF_OIDC_JWKS_URL = "https://identity.example.com/.well-known/jwks.json"
streamlit run streamlit_app.py
```

The application validates OIDC and uses the JWT `org_id`, subject, and roles.
There is no reviewer-name or client selector. Startup fails closed when the
manifest, storage, OIDC, or JWKS checks fail. Reviews, feedback, audit records,
and artifacts use the manifest-bound storage namespace.

Development mode is explicit and still requires the configured bearer token.
It accepts an `Authorization: Bearer` header from a local authentication proxy
or displays a password-style token sign-in form when Streamlit is launched
directly:

```powershell
$env:ITIRF_ENVIRONMENT = "development"
$env:ITIRF_AUTH_MODE = "development"
$env:ITIRF_DEV_SUBJECT = "developer-123"
$env:ITIRF_DEV_BEARER_TOKEN = "generate-at-least-32-random-characters"
```

Both paths validate `ITIRF_DEV_BEARER_TOKEN`. Development authentication is
rejected outside the development environment.

After development sign-in, choose **AI semantic mapping** or **Deterministic
only**. AI semantic mapping runs GLiNER2 first in two stages: select a configured
private-pack domain, then map only against that domain's journeys, actions, and
objects using its descriptions, examples, and aliases. The deterministic
pipeline validates allowed values and journey signatures, completes missing
non-conflicting canonical fields, calibrates confidence, expands steps, applies
policy, and routes uncertainty to review. Deterministic extraction is the
fallback when the governed AI result is weak or fails. Changing modes clears the
current result and review because strategy selection changes the configuration
digest. The model loads lazily on the first AI case and is then cached as a
Streamlit resource. Production does not expose the control and always uses the
manifest-selected strategy.

The sidebar also exposes the **Private Pack Builder** workspace. An
`ontology-curator` can create drafts from TXT, Markdown, CSV, generic JSON,
OpenAPI JSON/YAML, DOCX, and XLSX. Each file is limited to 10 MB, 10,000 parsed
sections, and 100,000 characters per section. Filenames and media types must
match; macros, embedded Office objects, external Office links, spreadsheet
formulas, and remote OpenAPI references are rejected.

For an existing pack, the UI can run ontology-constrained GLiNER2 extraction.
For a new pack, it can import structured AI proposal JSON. Both paths produce
draft-only candidates. Imported `EVIDENCE_LINKED` proposals must quote text
that exists in the referenced stable section ID. Unknown fields, missing
evidence, and invented quotes fail before the draft enters review.

```json
{
    "candidates": [
        {
            "identifier": "candidate-flight-booking",
            "kind": "JOURNEY",
            "canonical_value": "flight_booking",
            "grounding": "EVIDENCE_LINKED",
            "evidence": [
                {
                    "section_identifier": "section-source-id-1",
                    "quote": "Book a flight"
                }
            ],
            "model_confidence": 0.91
        }
    ],
    "templates": []
}
```

SMEs then upload one reviewed-definition JSON artifact or download the active
pack as a starting definition. The UI reports proposed values that were
accepted, rejected, or added by the SME. `ontology-approver` requires two
distinct subjects on the same revision digest. `ontology-publisher` requires a
validated draft, passing `EvaluationReport`, and the 64-character lowercase
SHA-256 digest of the mandatory private-ontology checkpoint. Publication writes
an immutable version directory and release-evidence JSON; rollback only switches
the active manifest reference.

The governing boundary is unchanged: AI proposes semantic mappings and draft
content; published private packs define allowed runtime values; deterministic
code validates, scores, expands approved templates, enforces policy, and routes
uncertainty to review.

## 14. Evaluation and Benchmarking APIs

Use `evaluate_framework()` with explicit expected cases:

```python
from itirf import ConversionStatus, EvaluationCase, evaluate_framework

report = evaluate_framework(
    framework,
    (
        EvaluationCase(
            text="Submit an insurance claim",
            expected_domain="insurance",
            expected_journey="claim_submission",
            expected_status=ConversionStatus.PASSED,
        ),
    ),
)
print(report.domain_accuracy, report.journey_accuracy)
```

Use `benchmark_framework()` for deterministic latency and throughput checks:

```python
from itirf import benchmark_framework

report = benchmark_framework(
    framework,
    ("Submit an insurance claim",),
    iterations=100,
    concurrency=16,
)
print(report.median_latency_ms, report.p95_latency_ms)
```

Do not compare cloud-provider latency or accuracy to deterministic mock
baselines without recording provider model, version, configuration, network
conditions, and runtime digest.

## 15. Testing

Run the standard suite without external provider calls:

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m unittest discover -s tests -v
```

Focused suites:

```powershell
python -m unittest tests.test_cli -v
python -m unittest tests.test_configuration -v
python -m unittest tests.test_framework -v
python -m unittest tests.test_review -v
python -m unittest tests.test_feedback -v
python -m unittest tests.test_replay -v
python -m unittest tests.test_isolation tests.test_isolation_e2e -v
python -m unittest tests.test_auth tests.test_streamlit_auth -v
python -m unittest tests.test_migration tests.test_distribution -v
python -m unittest tests.test_performance -v
python -m unittest tests.test_private_ontology_checkpoint -v
python -m unittest tests.test_source_ingestion tests.test_ontology_candidate_provider -v
python -m unittest tests.test_ontology_review tests.test_pack_compiler tests.test_pack_publication -v
```

Live providers are opt-in:

```powershell
$env:ITIRF_RUN_LIVE_TESTS = "1"
$env:ITIRF_LIVE_PROVIDERS = "ollama"              # openai, ollama, or gliner2
$env:OPENAI_API_KEY = "..."                       # only when testing OpenAI
$env:ITIRF_OPENAI_MODEL = "gpt-4.1-mini"          # optional
$env:ITIRF_OLLAMA_MODEL = "llama3.2"              # optional
$env:ITIRF_OLLAMA_BASE_URL = "http://localhost:11434" # optional
$env:ITIRF_GLINER2_MODEL = "fastino/gliner2-base-v1"  # optional
python -m unittest tests.test_provider_live_integration -v
```

Live calls may incur API cost or download large models. Missing prerequisites
are skipped; configured but failing services cause test failures. Select one
provider at a time with `ITIRF_LIVE_PROVIDERS` so unrelated credentials and
services are not required.

For auditable certification, use the runner rather than treating a skipped test
as evidence:

```powershell
# No cloud secret required; Ollama must already be running locally.
$env:ITIRF_OLLAMA_BASE_URL = "http://localhost:11434"
python tools/run_live_certification.py ollama --model llama3.2 `
    --endpoint $env:ITIRF_OLLAMA_BASE_URL --output ollama-certification.json

# OpenAI remains optional and fails closed when OPENAI_API_KEY is absent.
python tools/run_live_certification.py openai --model gpt-4.1-mini `
    --endpoint https://api.openai.com/v1 --output openai-certification.json
```

The manually dispatched **Local model certification** GitHub workflow installs
and tests either GLiNER2 or the real transformer grammar stack, then retains a
credential-free JSON evidence artifact. Supply an immutable grammar-model
revision for release evidence. GLiNER2 model revision pinning is not exposed by
the current adapter, so record the repository identifier and resolved runtime
version in deployment evidence.

## 16. Extension Points

Protocols under `itirf.ports` support replacement implementations for:

- providers and provider registries;
- domain and journey ranking;
- confidence strategies and ambiguity rules;
- journey expansion;
- feedback sources and sinks;
- decision sinks and event sinks;
- review repositories.

Prefer a narrow protocol implementation over subclassing the framework or
pipeline. Preserve immutable contracts, deterministic ordering, typed failures,
and evidence provenance. New providers should run the reusable provider
conformance tests before registration.

## 17. Operational Boundaries

- Treat domain packs, policies, provider/model versions, and framework
    manifests as immutable, private, client-specific deployment inputs.
- Bind requests, metadata, reviews, feedback, artifacts, replay, events, and
    storage to the same verified client, configuration digest, and contract.
- Pass provider credentials at runtime and keep them out of manifests, logs,
  traces, and review data.
- Treat `domain_scope` only as business filtering, never authorization.
- Use `SqliteClientStore` for the transactional single-instance baseline and a
    production durable-storage adapter for multi-instance workloads. JSON stores
    are development/migration compatibility adapters only.
- Run migration dry first, quarantine unprovable ownership, canary one client,
    and verify rollback before client-by-client production migration.
- Check provider failure retryability and use bounded retry behavior.
- Review redacted artifact output against organizational data requirements.
- Calibrate policy thresholds using representative evaluation data rather than
  changing them to make individual fixtures pass.

### 17.1 Identity and roles

OIDC validation covers signature, algorithm allowlist, issuer, audience,
expiry, issued-at time, subject, `org_id`, and non-empty roles. The verified
`org_id` must equal the manifest client. Grant only the required roles:

| Role | Permitted operation |
| --- | --- |
| `resolver` | Resolve an intent in the bound deployment. |
| `reviewer` | Create, inspect, decide, re-resolve, and archive review cases. |
| `replayer` | Replay a bound extracted-intent artifact; `resolver` is also required. |
| `exporter` | Persist and download the canonical structured-intent artifact. |
| `migration-admin` | Run client-data migration and rollback operations. |

Service constructors call centralized authorization and reject mismatched
clients or missing roles. Request metadata, `domain_scope`, object identifiers,
and storage paths cannot elevate permission.

### 17.2 Legacy migration

Migration is dry-run-first and requires an explicit operator subject, target
client, deployment manifest, and destination inside the bound storage root:

```powershell
$env:ITIRF_DEPLOYMENT_ROOT = "C:\deployments\client-a"
$env:ITIRF_DATA_ROOT = "D:\itirf-data"
$env:ITIRF_OPERATOR_SUBJECT = "migration-operator-123"
itirf migrate-client-data reviews legacy-reviews.json `
    D:\itirf-data\client-a\reviews.json --client-id client-a
itirf migrate-client-data reviews legacy-reviews.json `
    D:\itirf-data\client-a\reviews.json --client-id client-a --canary --apply
```

Review the source digest, backup digest, counts, and quarantine report. Any
record whose ownership cannot be proven blocks destination replacement. After
canary verification, rehearse rollback with the generated report before
migrating each remaining client separately. See [MIGRATIONS.md](MIGRATIONS.md).

### 17.3 Production release evidence

Version `0.9.0` is a breaking preview. Before `1.0.0`, fill a per-client copy of
`PRODUCTION_RELEASE_EVIDENCE.template.json` and validate it against the same
deployment root:

```powershell
itirf validate-release-evidence production-evidence.json
```

The gate requires approved production storage and encryption, tested backup
restore, canary and rollback evidence, named client acceptance, an independent
security report, report digests, and zero unresolved high or critical findings.
Repository tests cannot substitute for those external attestations.

## 18. Troubleshooting

| Symptom | Likely cause | Action |
| --- | --- | --- |
| `PackCompileError` | Missing file, invalid JSON, unknown field, or bad reference. | Read the path/message, fix the pack, and rerun validation. |
| `an extraction provider is required` | Builder has no provider. | Call `with_provider()` or select one from a configured registry. |
| `at least one domain pack is required` | Builder has no domains. | Compile and add at least one pack. |
| `unknown provider` | Registration name is absent. | Inspect `registry.available()` and registration spelling. |
| `ProviderConfigurationError` | Required adapter setting is missing. | Supply runtime configuration, never manifest credentials. |
| `ProviderUnavailableError` | Lazy adapter or optional dependency cannot load. | Install the relevant extra and verify its runtime service/model. |
| `NEEDS_HUMAN_REVIEW` | Hard ambiguity, component floor, or threshold blocked acceptance. | Inspect findings, suggestions, confidence components, and trace. |
| Unexpected cross-domain ambiguity | Input matches several loaded domains. | Pass a valid `domain_scope` when the caller knows the boundary. |
| Feedback has no visible effect | Target ID/type mismatch or policy clamp. | Inspect the adjustment, policy bounds, and decision-trace evidence. |
| Replay differs | Runtime bundle, scope, or extraction differs. | Compare configuration digests and semantic-diff the artifacts. |
| Principal mismatch or unauthorized operation | JWT client or roles do not match the deployment/operation. | Verify OIDC `org_id`, deployment binding, and least-privilege role mapping; do not override identity. |
| Startup readiness fails | Manifest, storage, OIDC, or JWKS is unavailable or inconsistent. | Correct the deployment input; never bypass readiness in production. |

## 19. Source Map

Use these modules when extending or diagnosing behavior:

| Area | Module |
| --- | --- |
| Public exports | `itirf.__init__` |
| Requests and result contracts | `itirf.contracts` |
| Framework builder/runtime | `itirf.framework` |
| Deterministic processing | `itirf.pipeline`, `itirf.kernel` |
| JSON compilation | `itirf.configuration` |
| Runtime composition | `itirf.composition` |
| Decision policy | `itirf.policy` |
| Providers and adapters | `itirf.providers`, `itirf.adapters`, `itirf.ports` |
| Review and feedback | `itirf.review`, `itirf.feedback` |
| Client identity and authorization | `itirf.contracts`, `itirf.auth` |
| Client storage and migration | `itirf.storage`, `itirf.sqlite_storage`, `itirf.migration` |
| Artifacts, export, and replay | `itirf.serialization`, `itirf.artifact_store`, `itirf.exporting`, `itirf.replay` |
| Readiness and release governance | `itirf.readiness`, `itirf.governance` |
| Evaluation and performance | `itirf.evaluation`, `itirf.benchmark` |
| Operator CLI | `itirf.cli` |

The test suite is the executable behavior reference for these contracts.