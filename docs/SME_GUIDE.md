# IntentMaker SME Guide

This guide is for subject-matter experts, business analysts, QA leads, and
domain authors who define how natural-language test intents map to business
journeys. It assumes you can edit JSON files and run basic PowerShell commands.

For application integration, provider development, deployment, and Python API
reference, see the [Developer Guide](DEVELOPER_GUIDE.md).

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

## 1. Your Role in IntentMaker

IntentMaker, also called ITIRF, turns a sentence such as:

> Submit an insurance claim

into a structured result containing a business domain, a journey, ordered
steps, confidence information, and any issues requiring review.

As a domain author, you own the business meaning:

- which words identify your domain;
- which actions and business objects form supported journeys;
- which steps belong to each journey;
- which entities are required or optional;
- which realistic examples must resolve correctly.

Developers own provider integration, Python code, runtime composition,
authentication, deployment, and custom storage or telemetry.

Each deployment belongs to exactly one client. Work only in the private pack
and deployment root assigned to that client. Do not copy vocabulary, fixtures,
reviews, feedback, source intents, artifacts, or evaluation examples between
clients.

## 2. Core Terms

| Term | Meaning | Insurance example |
| --- | --- | --- |
| Domain | A business area containing related processes. | `insurance` |
| Journey | A named business process. | `claim_submission` |
| Action | The normalized operation the user requests. | `submit` |
| Business object | The thing being acted on. | `claim` |
| Step | One ordered activity in a journey. | `upload` supporting documents |
| Entity | A typed value used by a journey. | `claim_id` |
| Vocabulary | Weighted terms that identify a domain. | `claim`, `policy` |
| Phrase | A weighted multiword domain signal. | `insurance claim` |
| Fixture | A repeatable example with an expected journey. | “Submit an insurance claim” |
| Provider | The component that extracts action, object, mode, entities, and confidence from text. | Mock, OpenAI, Ollama, or GLiNER2 |
| Policy | Rules for confidence, ambiguity, warnings, and review. | Default thresholds and component floors |
| Domain scope | A business filter restricting which configured domains can match; it does not authorize client access. | Only `insurance` |
| Review case | A result that a person must approve or reject. | An ambiguous claim request |

## 3. How Resolution Works

The framework performs these stages:

1. A provider extracts an action, business object, intent mode, confidence, and
   optional entities from the source sentence.
2. Domain vocabulary and phrases rank the eligible domains.
3. The action and business object rank journeys within the selected domain.
4. Policy rules inspect confidence components and ambiguities.
5. If accepted, the journey's template expands into ordered steps.
6. If unsafe or unclear, the result is routed to human review.

Domain files strongly influence stages 2, 3, and 5. They cannot repair a
provider that consistently extracts the wrong meaning; that requires developer
or model-owner involvement.

## 4. Before You Edit

### 4.1 Install the local tools

From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[review-ui]"
```

Confirm that the CLI is available:

```powershell
.\.venv\Scripts\itirf.exe --help
```

The examples below use `itirf`. If it is not on your path, use
`.\.venv\Scripts\itirf.exe` instead.

### 4.2 Start from a working pack

Your deployment owner may provide private starter packs such as:

- `domains/insurance`
- `domains/customer-management`
- `domains/travel`
- `domains/hr`

Use only a starter pack approved for the same client. Copy it inside that
client's deployment `domains/` directory and give it a unique lower-case
identifier, such as `claims-operations`. Do not use another client's pack as a
template. Do not edit generated files under `build/` or package private packs
inside the Python distribution.

### 4.3 Use the AI-assisted Private Pack Builder

Use the Streamlit **Private Pack Builder** when the client supplies many test
cases, requirements, glossaries, spreadsheets, or OpenAPI documents. The
workflow is:

1. Create a client-bound draft and upload TXT, Markdown, CSV, JSON, YAML, DOCX,
   or XLSX source files.
2. Inspect parsed sections and their stable evidence IDs.
3. Run constrained GLiNER2 for an existing domain, or import AI proposal JSON
   for a new domain.
4. Review every proposed domain, journey, action, object, alias, entity,
   example, fixture, and template against the quoted client evidence.
5. Upload one reviewed-definition JSON artifact. AI confidence is advisory;
   the reviewed definition is the SME-owned content.
6. Inspect the disposition view: accepted AI values, rejected AI values, and
   values added by the SME.
7. Obtain two approvals from distinct subjects on the identical revision.
8. Deterministically validate, evaluate, and publish the exact version.

Uploads are limited to 10 MB per file, 10,000 sections, and 100,000 characters
per section. Unsafe filenames, mismatched media types, macros, embedded or
externally linked Office content, spreadsheet formulas, and remote OpenAPI
references are rejected.

AI proposals never become runtime ontology directly. An evidence-linked
proposal must name a displayed section ID and quote text present in that
section. AI-inferred templates are explicitly marked as requiring SME
authorship. Reject unsupported concepts rather than editing evidence to make a
proposal appear grounded.

The reviewed-definition JSON is a single authoring artifact. A minimal example
is shown below; real definitions normally add aliases, phrases, entities, and
fixtures.

```json
{
  "identifier": "travel",
  "version": "1.2.0",
  "description": "Approved travel booking journeys",
  "vocabulary": [["travel", 5], ["flight", 4]],
  "journeys": [
    {
      "identifier": "flight_booking",
      "action": "book",
      "business_object": "flight",
      "steps": [
        {"intent": "navigate", "target": "travel search"},
        {"intent": "submit", "target": "flight booking"}
      ],
      "template_id": "flight_booking",
      "priority": 0,
      "required_entities": [],
      "optional_entities": [],
      "description": "Book an available flight",
      "examples": ["Book a flight"]
    }
  ],
  "action_aliases": [],
  "object_aliases": [],
  "phrases": [["book a flight", 6]],
  "entities": [],
  "fixtures": [],
  "contract_version": "1.6.0",
  "priority": 0
}
```

Versions must use canonical `MAJOR.MINOR.PATCH` form. Any edit changes the
revision digest and clears prior approvals. Publication additionally requires
passing semantic quality gates and records the approvers, evaluation metrics,
pack digest, checkpoint digest, publisher, and timestamp in release evidence.

## 5. Domain Pack Layout

Each domain has four required JSON files and up to three optional files:

```text
domains/<domain-name>/
  manifest.json             required: identity, version, aliases
  vocabulary.json           required: weighted domain terms
  business_journeys.json    required: supported business processes
  step_templates.json       required: reusable ordered steps
  phrases.json              optional: weighted multiword signals
  entities.json             optional: entity definitions
  fixtures.json             optional but strongly recommended: tests
```

JSON rules apply everywhere:

- property names and string values use double quotes;
- comments are not allowed;
- trailing commas are not allowed;
- duplicate property names are rejected;
- unknown fields are rejected;
- identifiers and references are case-sensitive unless stated otherwise.

Run validation after every small edit. This makes errors easier to locate.

## 6. Authoring Workflow

Use this loop for a new domain or any meaningful change:

1. Define the domain identity in `manifest.json`.
2. Add unique, meaningful signals to `vocabulary.json` and `phrases.json`.
3. Define entities that journeys can reference.
4. Define one journey for each supported action and business-object outcome.
5. Define or reuse a step template for every journey.
6. Add positive fixtures for every journey and representative wording.
7. Validate the pack.
8. Run fixtures and inspect metrics.
9. Test uncertain wording in the review UI.
10. Ask the deployment owner to select the exact new version in the
  client-bound framework manifest.
11. Submit the pack, examples, and evaluation output through the client's
  approved review channel.

The following sections describe every file.

## 7. `manifest.json`

The manifest identifies and versions the pack:

```json
{
  "identifier": "insurance",
  "version": "1.1.0",
  "contract_version": "1.6.0",
  "priority": 0,
  "action_aliases": {
    "filing": {
      "action": "submit",
      "confidence": 0.85
    }
  }
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `identifier` | Yes | Unique domain name used in scopes and results. |
| `version` | Yes | Pack version selected by framework manifests. |
| `contract_version` | No | Contract version; defaults to `1.5.0`. Supported values are `1.5.0` and `1.6.0`. |
| `priority` | No | Integer tie-break priority between domain candidates. Defaults to `0`. |
| `action_aliases` | No | Maps provider wording to a normalized journey action. |

An alias entry has only:

- `action`: a non-empty normalized action such as `submit`;
- `confidence`: a numeric confidence supplied for that normalization.

Alias phrases must not conflict after case normalization. Use aliases for true
business-language equivalents, not as a general way to raise scores.

### Versioning guidance

- Increment the version whenever a published pack changes.
- Treat an identifier plus version as an immutable release.
- Coordinate version changes with the developer maintaining the framework
  manifest; it selects exact domain versions.
- Use the contract version already used by current repository packs unless a
  developer confirms a migration.

## 8. `vocabulary.json`

Vocabulary is a JSON object mapping one term to a positive integer weight:

```json
{
  "claim": 10,
  "policy": 10,
  "insurance": 8,
  "premium": 6,
  "coverage": 6
}
```

Vocabulary helps rank domains. Follow these rules:

- use terms a user is likely to write;
- prefer words that distinguish this domain from every other loaded domain;
- assign larger weights to stronger domain signals;
- use only positive integers;
- avoid empty, duplicated, or case-only duplicate terms;
- include every journey's business object in either vocabulary or phrases.

A journey whose business object is not searchable is rejected during
validation. For example, a journey with `"business_object": "claim"` requires
`claim` to appear in `vocabulary.json` or `phrases.json`.

Avoid adding generic words such as `create`, `update`, `request`, `details`, or
`submit` as strong domain signals. Actions belong in journey matching, while
vocabulary should distinguish the business area.

## 9. `phrases.json`

Phrases use the same positive-integer format as vocabulary but represent
multiword domain signals:

```json
{
  "insurance claim": 10,
  "policy coverage": 8
}
```

Use phrases when the combined words carry more meaning than each word alone.
Punctuation-safe matching is built in. Phrase keys are compared without case,
so case-only duplicates are invalid.

This file is optional. Use `{}` or omit the file when the domain has no useful
phrases.

## 10. `entities.json`

Entities describe values that journeys may require or optionally use:

```json
[
  {
    "name": "claim_id",
    "type": "string",
    "description": "Stable insurance claim identifier"
  },
  {
    "name": "policy_number",
    "type": "string",
    "description": "Policy associated with the claim"
  }
]
```

| Field | Required | Meaning |
| --- | --- | --- |
| `name` | Yes | Unique entity name. |
| `type` | No | Non-empty type label; defaults to `string`. |
| `description` | No | Human-readable meaning. |

Entity names must be unique without regard to case. Every name listed in a
journey's `required_entities` or `optional_entities` must be defined here.

Use required entities only when the journey is unsafe or unusable without the
value. Missing required entities create a hard ambiguity and route the result
to review. Optional entities enrich a result without blocking it.

This file is optional when no journeys reference entities.

## 11. `business_journeys.json`

This non-empty array defines supported business processes:

```json
[
  {
    "identifier": "claim_submission",
    "action": "submit",
    "business_object": "claim",
    "template": "claim_submission",
    "priority": 10,
    "required_entities": [],
    "optional_entities": ["claim_id", "policy_number"]
  }
]
```

| Field | Required | Meaning |
| --- | --- | --- |
| `identifier` | Yes | Unique journey name within the domain. |
| `action` | Yes | Normalized action expected from extraction. |
| `business_object` | Yes | Object expected from extraction and searchable in the pack. |
| `template` | Yes | Existing key in `step_templates.json`. |
| `priority` | No | Integer tie-break priority; defaults to `0`. |
| `required_entities` | No | Entity names whose absence blocks acceptance. |
| `optional_entities` | No | Entity names that enrich the journey. |

Journey identifiers are unique without regard to case. Two journeys cannot
have the same action, business object, and priority; that creates an ambiguous
priority and is rejected.

### Journey design checklist

- The identifier describes one stable business outcome.
- The action is a normalized verb, not a sentence.
- The business object is a stable noun used by real users.
- The object appears in vocabulary or phrases.
- The referenced template exists and represents the process.
- Required entities are truly blocking.
- Fixtures cover the action-object combination.

Priority breaks ties; it should not replace clear journey definitions. If two
journeys share the same action and object but differ only by subtle context,
discuss provider extraction or additional entities with a developer.

## 12. `step_templates.json`

Templates map a template identifier to a non-empty ordered list of steps:

```json
{
  "claim_submission": [
    {"intent": "navigate", "target": "claim submission"},
    {"intent": "enter_data", "target": "claim details"},
    {"intent": "upload", "target": "supporting documents"},
    {"intent": "submit", "target": "insurance claim"}
  ]
}
```

A normal step has:

- `intent`: required, non-empty activity name;
- `target`: optional string describing what the activity operates on.

Use stable, reusable intent names such as `navigate`, `enter_data`, `validate`,
`upload`, and `submit`. Targets should describe business meaning rather than a
fragile screen coordinate or selector.

### Reusing steps with includes

One template can include another:

```json
{
  "shared_validation": [
    {"intent": "validate", "target": "required fields"}
  ],
  "claim_submission": [
    {"intent": "navigate", "target": "claim submission"},
    {"include": "shared_validation"},
    {"intent": "submit", "target": "insurance claim"}
  ]
}
```

An include object may contain only `include`. Included steps are expanded at
compile time. Missing templates, empty templates, and circular chains such as
`A -> B -> A` are rejected.

## 13. `fixtures.json`

Fixtures are deterministic examples used by `run-fixtures` and `evaluate`:

```json
[
  {
    "text": "Submit an insurance claim",
    "expected_journey": "claim_submission",
    "business_action": "submit",
    "business_object": "claim",
    "intent_mode": "HIGH_LEVEL_JOURNEY"
  }
]
```

| Field | Required | Meaning |
| --- | --- | --- |
| `text` | Yes | Natural-language example. |
| `expected_journey` | Yes | Journey that must be selected. |
| `business_action` | Yes | Deterministic extracted action for this fixture. |
| `business_object` | Yes | Deterministic extracted object for this fixture. |
| `intent_mode` | No | Defaults to `HIGH_LEVEL_JOURNEY`. |

Valid modes are:

- `HIGH_LEVEL_JOURNEY`: resolve a business journey and expand its template;
- `DETAILED_PROCEDURAL`: preserve detailed provider steps;
- `MIXED`: merge high-level and detailed intent information.

Fixtures do not test how a live model extracts the action and object. The CLI
creates a deterministic fixture provider from the values in each fixture and
then tests domain/journey resolution. Live-provider behavior requires separate
integration tests owned with developers.

### Fixture coverage

At minimum, add:

- one clear fixture for every journey;
- common approved wording variants;
- wording containing the domain's strongest vocabulary and phrases;
- modes that the journey is expected to support.

Keep ambiguous, unsupported, and negative examples in a separately agreed
evaluation process; the built-in domain fixture command expects each fixture
to produce `PASSED` and its named journey.

## 14. Validate and Evaluate

### 14.1 Validate structure

```powershell
itirf validate-domain domains/insurance
```

Success is machine-readable JSON:

```json
{"identifier": "insurance", "valid": true, "version": "1.1.0"}
```

Failure is JSON on the error stream and returns exit code `2`. Fix the named
path and message before continuing.

### 14.2 Run fixtures

```powershell
itirf run-fixtures domains/insurance
```

The current insurance pack reports:

```json
{
  "case_count": 2,
  "confidence_brier_score": 0.0025,
  "domain_accuracy": 1.0,
  "false_pass_rate": 0.0,
  "false_review_rate": 0.0,
  "journey_accuracy": 1.0
}
```

Interpret the fields as follows:

| Metric | Meaning |
| --- | --- |
| `case_count` | Number of fixtures evaluated. |
| `domain_accuracy` | Fraction selecting the expected domain. |
| `journey_accuracy` | Fraction selecting the expected journey. |
| `false_pass_rate` | Fraction incorrectly accepted against expected status. |
| `false_review_rate` | Fraction incorrectly sent to review. |
| `confidence_brier_score` | Calibration error; lower is better for this dataset. |

### 14.3 Evaluate

```powershell
itirf evaluate domains/insurance
```

In version `0.9.0`, `evaluate` runs the same domain-fixture evaluation path as
`run-fixtures`. It does not accept `--policy`. Developers can use the Python
evaluation API for custom cross-domain cases and expected statuses.

## 15. Test a Raw Intent

The CLI has no `resolve` command. Use one of these supported paths.

### Command-line example

```powershell
$env:PYTHONPATH = "$PWD\src"
python app.py "Verify insurance claim submission is successful"
```

The checked-in `app.py` is an insurance example, not a general authoring UI.

### Review UI

```powershell
$env:ITIRF_DEPLOYMENT_ROOT = "C:\deployments\client-a"
$env:ITIRF_DATA_ROOT = "D:\itirf-data"
$env:ITIRF_OIDC_ISSUER = "https://identity.example.com"
$env:ITIRF_OIDC_AUDIENCE = "itirf-client-a"
$env:ITIRF_OIDC_JWKS_URL = "https://identity.example.com/.well-known/jwks.json"
streamlit run streamlit_app.py
```

Open the UI through the approved authentication proxy. The signed identity
must belong to the manifest-bound client and include the roles needed for the
action. There is no client or reviewer selector. The UI loads only packs named
at exact versions by that client's manifest. Enter an intent, select
**Resolve**, and inspect:

- conversion status;
- selected domain and journey;
- overall confidence;
- ambiguity codes;
- suggested values;
- expanded step intents.

The UI does not expose every trace or result field. Ask a developer for the
full serialized result when deeper evidence is needed.

## 16. Understand Outcomes

| Status | Meaning | SME action |
| --- | --- | --- |
| `PASSED` | The policy accepted the domain and journey. | Confirm the business meaning and steps are correct. |
| `PASSED_WITH_WARNING` | The result is accepted but has a soft finding. | Review the warning and decide whether downstream use is appropriate. |
| `NEEDS_HUMAN_REVIEW` | A hard ambiguity, low component, or threshold blocked acceptance. | Review suggestions and evidence; correct or reject the case. |
| `PROVIDER_FAILURE` | The extraction provider failed. | Escalate service, credential, model-output, or retry issues to a developer. |

Confidence has extraction, domain, journey, and overall components. The
default policy uses an overall pass threshold of `0.9`, a review threshold of
`0.8`, and component floors of `0.7`. A high overall score does not override a
hard ambiguity or a failed component floor.

Do not tune vocabulary or policy merely to push one score above a threshold.
Use a representative fixture/evaluation set and investigate the failed stage.

## 17. Diagnose Review Cases

Use this order:

1. Read the conversion status.
2. Check whether domain and journey are present.
3. Read ambiguity codes and suggestions.
4. Compare extraction terms to the journey's action and object.
5. Confirm the object is searchable in vocabulary or phrases.
6. Confirm required entities are present or truly required.
7. Check for another domain or journey with a similar signal.
8. Inspect the full trace with a developer when the visible result is not
   enough.

Common findings:

| Finding | Typical cause | Appropriate response |
| --- | --- | --- |
| `MISSING_BUSINESS_ACTION` | Provider found no usable action. | Add a genuine action alias or escalate extraction quality. |
| `MISSING_BUSINESS_OBJECT` | Provider found no usable object. | Clarify input wording; verify provider extraction and domain terminology. |
| `MULTIPLE_DOMAIN_MATCH` | Several domains have close signals. | Use a caller domain scope or improve distinctive terminology. |
| `MULTIPLE_JOURNEY_MATCH` | Several journeys match too closely. | Review action/object design and priorities; do not hide a real ambiguity. |
| `MISSING_REQUIRED_ENTITY` | A required value was not extracted. | Supply it, make it optional if non-blocking, or improve entity extraction. |
| `MISSING_PROCEDURAL_STEPS` | Detailed or mixed mode lacks required steps. | Correct the provider input/mode or escalate to provider owners. |
| `PROCEDURAL_TEMPLATE_CONFLICT` | Provider and template details conflict. | Review template meaning and extracted steps with a developer. |
| `INSUFFICIENT_DETAIL` | The intent lacks useful procedural detail. | Ask for clarification or accept the warning according to process. |

## 18. Use the Review UI

The bundled UI supports one active result and case in the current browser
session. Review actions use the authenticated subject for audit history; never
share accounts or bearer tokens.

The identity needs `resolver` to resolve, `reviewer` to manage cases, and
`exporter` to export final artifacts. Missing roles fail closed; ask the
deployment owner for least-privilege access rather than changing request data.

### 18.1 Choose the authoritative source first

Do not correct a field from memory or simply accept the highest UI suggestion.
Use the first applicable approved source in this order:

1. The client-approved requirement, user story, acceptance criteria, or test
  case in the system of record.
2. The client's approved business-process repository or named process owner.
3. The current private domain pack selected by the deployment manifest:
  - `manifest.json` for the domain identity and approved action aliases;
  - `business_journeys.json` for journey, action, business object, and entity
    requirements;
  - `vocabulary.json` and `phrases.json` for approved domain and object terms;
  - `step_templates.json` for ordered business steps;
  - `entities.json` for entity names and meanings.
4. Provider evidence, confidence, suggestions, ambiguities, and trace for
  diagnosis only. These can identify what may be wrong but cannot establish
  the correct business answer.

Use only sources belonging to the current client and approved pack version.
Never consult another client's pack, review, feedback, artifact, or example.
When two approved sources disagree, reject or pause the case and ask the source
owners to resolve the conflict.

### 18.2 Field-by-field correction guide

| UI field | Correct it when | Source to consult | Incorrect or missing example | Example correction | Decision reason evidence |
| --- | --- | --- | --- | --- | --- |
| **Corrected source text** | The submitted wording has a typo, omits a material condition, or differs from the approved test case. | Requirement, user story, acceptance criteria, or test-management record. | `Update cliam CLM-100` | `Update insurance claim CLM-100` | Record the requirement/test-case ID and the corrected clause. |
| **Corrected domain** | The result chose the wrong business area or could not select one. | Approved process repository, process owner, and private domain `manifest.json`. | Result: `customer-management`; requirement concerns a policy claim. | `insurance` | Record the process reference and manifest domain identifier. |
| **Corrected journey** | The domain is right but the selected process outcome is wrong or missing. | `business_journeys.json` in the selected private domain and the approved process definition. | Result: `claim_submission`; requirement updates an existing claim. | `claim_update` | Record the journey identifier and process/requirement reference. |
| **Corrected business action** | The provider normalized the verb incorrectly and no selected journey correction already supplies the intended semantics. | Journey `action`, approved `action_aliases`, and requirement wording. | Extracted intent means `submit`; approved process says amend an existing record. | `update` | Record the journey action or alias and source clause. |
| **Corrected business object** | The provider identified the wrong object or used wording not matching the approved domain model. | Journey `business_object`, `vocabulary.json`, `phrases.json`, and process glossary. | Extracted object: `policy`; test acts on a claim. | `claim` | Record the journey/object definition and glossary reference. |
| **Corrected expected outcome** | The outcome is missing, too vague, or conflicts with acceptance criteria. | Approved acceptance criteria or expected result in the test-management record. | `Request succeeds` | `Claim status changes to Submitted and a confirmation is displayed` | Record the acceptance-criterion/test-step ID. |

Blank business action, business object, or expected outcome means no correction.
It does not delete the original or derived field. Domain and journey values are
selected from the current deployment, which prevents inventing an unconfigured
identifier.

### 18.3 Walkthrough: approve without corrections

Use this path when the result was routed to review because of a threshold or
warning, but the proposed business meaning agrees with the authoritative source.

1. Compare source text, domain, journey, and visible steps with the requirement
  and approved process definition.
2. Confirm that no correction control needs a different value.
3. Enter a reason such as: `Confirmed against AC-204 and Claims Process 4.2;
  proposed domain and journey are correct.`
4. Select **Approve**, then **Apply corrections and re-resolve**.
5. Inspect the separate final result before export.

Do not approve merely because confidence is close to the pass threshold.

### 18.4 Walkthrough: correct source text

Example: the submitted sentence is `Cancel booking after payment`, but approved
test case `TC-881` says `Cancel booking before payment`.

1. Open `TC-881` in the client's test-management system.
2. Enter the exact approved wording in **Corrected source text**.
3. Leave other correction fields unchanged unless their own approved sources
  also prove they are wrong.
4. Record: `Corrected timing condition to match TC-881 step 2.`
5. Approve and re-resolve. The provider runs again against the corrected text.

If the requirement itself is unclear, reject or escalate instead of rewriting it.

### 18.5 Walkthrough: correct domain

Example: the UI proposes `customer-management`, while the approved process is
the insurance claim lifecycle.

1. Confirm the process in the approved business repository.
2. Confirm the exact domain identifier in the current private `manifest.json`.
3. Select `insurance` in **Corrected domain**.
4. Select a journey valid for that domain if the journey also needs correction.
5. Record: `Domain confirmed by Claims Process CP-12 and insurance manifest.`

If the required domain is not offered, do not type or substitute another one.
The deployment manifest or private pack needs developer review.

### 18.6 Walkthrough: correct journey

Example: the UI proposes `claim_submission`, but the requirement modifies an
existing claim.

1. Open the selected domain's `business_journeys.json` or approved process view.
2. Verify that `claim_update` represents the required outcome.
3. Select `claim_update` in **Corrected journey**.
4. Record: `REQ-410 modifies an existing claim; mapped to claim_update.`
5. Re-resolve and verify the final steps match the update process.

If no configured journey matches, reject or escalate for a domain-pack change.

### 18.7 Walkthrough: correct business action

Example: the source says `Amend claim details`, the provider proposes `submit`,
and the approved journey defines the action as `update`.

1. Verify `update` in the journey definition or approved action alias.
2. Enter `update` in **Corrected business action**.
3. Record the journey identifier and relevant requirement wording.
4. Re-resolve and confirm the selected journey and steps remain consistent.

Do not invent a verb to make ranking pass. If the journey and action definition
disagree, ask the process owner and domain author to correct the source model.

### 18.8 Walkthrough: correct business object

Example: the provider proposes `policy`, while the action operates on a `claim`.

1. Verify the journey's `business_object` and the approved glossary term in
  `vocabulary.json` or `phrases.json`.
2. Enter `claim` in **Corrected business object**.
3. Record: `Object confirmed by claim_update business_object and glossary.`
4. Re-resolve and inspect both domain and journey because object changes can
  affect both rankings.

Escalate when the business uses a new object that is absent from the private pack.

### 18.9 Walkthrough: correct expected outcome

Example: the result says only `Request succeeds`, but acceptance criterion
`AC-205` requires a status transition and confirmation.

1. Open the approved acceptance criterion or expected test result.
2. Enter a concise business outcome, not implementation details or selectors.
3. Example: `Claim status changes to Submitted and a confirmation is displayed`.
4. Record: `Expected outcome copied from AC-205.`
5. Re-resolve and verify the final JSON retains the intended outcome.

Do not infer an outcome from current application behavior when it conflicts
with the approved requirement; that may be a product defect.

### 18.10 Walkthrough: combine corrections

Use combined corrections when one source proves several fields are related.
For `Update cliam CLM-100`, approved requirement `REQ-410` and the private pack
may support all of these together:

| Field | Correction |
| --- | --- |
| Source text | `Update insurance claim CLM-100` |
| Domain | `insurance` |
| Journey | `claim_update` |
| Business action | `update` |
| Business object | `claim` |
| Expected outcome | `Claim changes are saved and the updated status is displayed` |

Record one reason that cites every authority used. Review the controls as a set
before approval; contradictory corrections can produce an ineligible result.

### 18.11 Fields that cannot be corrected directly

Some exported JSON fields are evidence or governed output and therefore have no
manual UI editor:

| Field | What to do when it is wrong |
| --- | --- |
| Confidence, ambiguities, suggestions, trace | Correct the proven input field or escalate provider/policy behavior. Never type a preferred score. |
| Entities | Correct source text when the value is wrong or missing; escalate extraction or `entities.json` when the approved text is already clear. |
| Preconditions | Refer to the requirement and domain model; request a pack/provider change when missing. |
| Steps | First verify the selected journey. If the journey is correct but steps are wrong, request a reviewed `step_templates.json` change. Do not edit exported steps manually. |
| Metadata, client ID, configuration digest, contract version | Never alter them. They prove deployment ownership and provenance. Escalate any mismatch immediately. |
| Confidence policy or ranking weights | Use representative evaluation and the governed policy-change process; never change them to force one case through review. |

### 18.12 Reject or escalate instead of correcting

Reject or pause the case when:

- the approved requirement is contradictory, incomplete, or not yet approved;
- two authoritative sources disagree;
- the needed domain or journey is not configured;
- the correction would require inventing an action, object, outcome, or step;
- required entities cannot be established from an approved source;
- re-resolution remains ineligible or does not match the approved correction;
- the result appears to expose another client's data or configuration.

A useful rejection reason identifies the source and the blocker without copying
sensitive payloads, for example: `REQ-410 and Process CP-12 disagree on whether
the claim is submitted or updated; process-owner decision required.`

### Resolve and create a case

1. Sign in through the deployment's identity provider.
2. Enter the test intent.
3. Select **Resolve**.
4. If the result is `NEEDS_HUMAN_REVIEW`, the UI creates a `PENDING` case in
  the client-bound transactional review store.

### Approve

1. Enter corrected domain and journey values when needed.
2. Enter a useful decision reason.
3. Select **Approve**.

Corrections are advisory history attached to the approval. Approval does not
change the original result.

### Apply corrections and export

1. After approval, select **Apply corrections and re-resolve**.
2. Confirm the final status, domain, journey, and ordered final steps.
3. Select **Export structured-intent JSON**. This is the only downloadable
  output and includes downstream eligibility data when applicable.

Re-resolution stores a separate final result and preserves the original result
and approval history. Export requires the `exporter` role and saves only to the
same client and configuration-bound artifact store. Do not move downloaded
artifacts to another client deployment.

### Reject

1. Enter the reason the intent should not be accepted.
2. Select **Reject**.

A rejection reason is required.

### Archive

After approval, resolution, or rejection, select **Archive** to move the case
to its final archived state. The complete transition history is displayed in
the UI.

The UI does not automatically publish feedback. A developer must explicitly
publish approved adjustments to this deployment's client-bound feedback store.
Feedback must never be pooled or learned across clients.

## 19. Common Validation Errors

| Error text or category | Cause | Fix |
| --- | --- | --- |
| `required file is missing` | One of the four required files is absent. | Restore the file with the exact expected name. |
| `invalid JSON at line ..., column ...` | Quote, comma, bracket, or other JSON syntax error. | Open the named file and correct the indicated location. |
| `duplicate JSON key` | A property appears twice in one object. | Keep one property and merge the intended content. |
| `unknown ... fields` | A misspelled or unsupported property was added. | Use only fields listed in this guide. |
| `unsupported contract version` | The pack names an unsupported contract. | Use `1.5.0` or `1.6.0` after confirming with a developer. |
| `duplicate or empty vocabulary/phrase term` | Term is blank or duplicates another after case normalization. | Remove or rename the term. |
| `weight ... must be a positive integer` | Weight is zero, negative, decimal, boolean, or text. | Use an integer greater than zero. |
| `missing template` | A journey/include references an absent template. | Add the template or fix the reference. |
| `circular template reference` | Includes form a cycle. | Break the include chain. |
| `duplicate journey` | Journey identifiers duplicate without regard to case. | Give each journey a unique identifier. |
| `ambiguous journey priority` | Same action, object, and priority occur twice. | Correct the model or assign intentional distinct priorities. |
| `unreachable journey` | Business object is absent from vocabulary and phrases. | Add a searchable domain term or correct the object. |
| `unknown required/optional entity` | Journey references an undefined entity. | Add it to `entities.json` or remove the reference. |

## 20. Quality Checklist

Before requesting a domain release, confirm:

- [ ] The identifier is unique and matches the intended domain scope.
- [ ] The version was incremented for a published-pack change.
- [ ] Vocabulary emphasizes distinctive business terms.
- [ ] Generic terms do not dominate domain ranking.
- [ ] Every journey has a unique, stable identifier.
- [ ] Every journey's business object is searchable.
- [ ] Every journey references an existing, non-empty template.
- [ ] Required entities are genuinely blocking.
- [ ] Every referenced entity is defined.
- [ ] Includes are reusable and acyclic.
- [ ] Every journey has at least one clear fixture.
- [ ] Common approved wording variants have fixtures.
- [ ] `validate-domain` succeeds.
- [ ] `run-fixtures` reports the expected case count and perfect expected-match
      accuracy for release fixtures.
- [ ] Raw-intent checks were performed with the intended provider.
- [ ] Ambiguous results were reviewed rather than hidden through weights.
- [ ] A developer updated and validated the framework manifest when the pack
      version changed.
- [ ] The pack, fixtures, outputs, and review evidence remain inside the
  assigned client's approved systems.

## 21. Change Review Guidance

Include these items in a domain-pack change request:

- business reason and affected journeys;
- old and new pack versions;
- files and identifiers changed;
- new or updated fixtures;
- `validate-domain` output;
- `run-fixtures` or evaluation output;
- examples of raw intents checked with the target provider;
- known ambiguities or expected review behavior;
- framework manifest update when applicable.

Reviewers should look for business correctness first, then overlap with other
domains, fixture coverage, required-entity impact, and template stability.

## 22. When to Escalate

Ask a developer or platform owner for help when:

- the provider extracts the wrong action, object, mode, entity, or confidence;
- a live provider fails, times out, or requires credentials or a model;
- policy thresholds or ambiguity severities need changing;
- the framework must load a new pack version or domain;
- domain scoping must be enforced by an application;
- full trace, artifact replay, or semantic diff is required;
- review corrections must be re-resolved or published as feedback;
- authentication, authorization, client-bound review storage, or deployment is needed;
- the verified client or role does not permit the requested review or export;
- a custom evaluation dataset or expected non-pass status is required.

Provide the source intent, pack version, provider/model identity, configuration
digest when available, conversion status, ambiguities, and expected business
outcome. Do not include credentials in the report.

## 23. Command Quick Reference

```powershell
# Compile a domain pack
itirf validate-domain C:\deployments\client-a\domains\insurance

# Run deterministic domain fixtures
itirf run-fixtures C:\deployments\client-a\domains\insurance

# Run the current fixture evaluation path
itirf evaluate C:\deployments\client-a\domains\insurance

# Validate developer-owned configuration
itirf validate-policy C:\deployments\client-a\policies\default\policy.json
itirf validate-manifest C:\deployments\client-a\frameworks\default\manifest.json

# Start the review application
$env:ITIRF_DEPLOYMENT_ROOT = "C:\deployments\client-a"
$env:ITIRF_DATA_ROOT = "D:\itirf-data"
streamlit run streamlit_app.py
```

IntentMaker `0.9.0` does not provide a raw-text `itirf resolve` command. Use
the authenticated review UI, `app.py`, or a deployment-bound developer SDK
integration. Validation commands may read an explicitly named private pack;
runtime commands must use the operator-controlled deployment root.