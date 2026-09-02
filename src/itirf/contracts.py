from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
import re


_CLIENT_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _validate_client_identifier(value: str, label: str) -> None:
    if not _CLIENT_IDENTIFIER.fullmatch(value):
        raise ValueError(f"{label} must be a path-safe client identifier")


class IntentMode(StrEnum):
    HIGH_LEVEL_JOURNEY = "HIGH_LEVEL_JOURNEY"
    DETAILED_PROCEDURAL = "DETAILED_PROCEDURAL"
    MIXED = "MIXED"


class ConversionStatus(StrEnum):
    PASSED = "PASSED"
    PASSED_WITH_WARNING = "PASSED_WITH_WARNING"
    NEEDS_HUMAN_REVIEW = "NEEDS_HUMAN_REVIEW"
    PROVIDER_FAILURE = "PROVIDER_FAILURE"


class AmbiguitySeverity(StrEnum):
    HARD = "HARD"
    SOFT = "SOFT"


class ReviewStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    RESOLVED = "RESOLVED"
    REJECTED = "REJECTED"
    ARCHIVED = "ARCHIVED"


class PackDraftStatus(StrEnum):
    CREATED = "CREATED"
    INGESTED = "INGESTED"
    EXTRACTED = "EXTRACTED"
    IN_REVIEW = "IN_REVIEW"
    FIRST_APPROVED = "FIRST_APPROVED"
    SECOND_APPROVED = "SECOND_APPROVED"
    VALIDATED = "VALIDATED"
    PUBLISHED = "PUBLISHED"
    CHANGES_REQUIRED = "CHANGES_REQUIRED"
    REJECTED = "REJECTED"


class OntologyCandidateKind(StrEnum):
    DOMAIN = "DOMAIN"
    JOURNEY = "JOURNEY"
    ACTION = "ACTION"
    BUSINESS_OBJECT = "BUSINESS_OBJECT"
    ALIAS = "ALIAS"
    ENTITY = "ENTITY"
    EXAMPLE = "EXAMPLE"
    FIXTURE = "FIXTURE"


class ProposalGrounding(StrEnum):
    EVIDENCE_LINKED = "EVIDENCE_LINKED"
    AI_INFERRED_REQUIRES_SME_AUTHORSHIP = "AI_INFERRED_REQUIRES_SME_AUTHORSHIP"


@dataclass(frozen=True)
class ClientPrincipal:
    client_identifier: str
    subject: str
    roles: tuple[str, ...]
    issuer: str

    def __post_init__(self) -> None:
        _validate_client_identifier(self.client_identifier, "client_identifier")
        for field_name in ("client_identifier", "subject", "issuer"):
            if not getattr(self, field_name).strip():
                raise ValueError(f"{field_name} is required")
        normalized_roles = tuple(role.strip().casefold() for role in self.roles)
        if not normalized_roles or any(not role for role in normalized_roles):
            raise ValueError("at least one non-empty client role is required")
        if len(set(normalized_roles)) != len(normalized_roles):
            raise ValueError("client roles must not contain duplicates")

    def require_role(self, role: str) -> None:
        if role.strip().casefold() not in {
            item.strip().casefold() for item in self.roles
        }:
            raise PermissionError("client principal is not authorized for this operation")


def authorize_principal(
    principal: ClientPrincipal,
    client_identifier: str,
    *required_roles: str,
) -> None:
    if principal.client_identifier != client_identifier:
        raise PermissionError("client principal does not match deployment binding")
    for role in required_roles:
        principal.require_role(role)


@dataclass(frozen=True)
class DeploymentBinding:
    client_identifier: str
    storage_namespace: str
    manifest_digest: str

    def __post_init__(self) -> None:
        _validate_client_identifier(self.client_identifier, "deployment client")
        _validate_client_identifier(self.storage_namespace, "storage namespace")
        if not self.client_identifier.strip() or not self.storage_namespace.strip():
            raise ValueError("deployment client and storage namespace are required")
        if len(self.manifest_digest) != 64 or any(
            character not in "0123456789abcdef" for character in self.manifest_digest
        ):
            raise ValueError("manifest digest must be a lowercase SHA-256 digest")

    def authorize(self, principal: ClientPrincipal, *required_roles: str) -> None:
        authorize_principal(principal, self.client_identifier, *required_roles)


@dataclass(frozen=True)
class ResolutionContext:
    request_id: str = ""
    correlation_id: str = ""
    client_identifier: str = ""
    caller_metadata: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        for field_name in ("request_id", "correlation_id", "client_identifier"):
            value = getattr(self, field_name)
            if value and not value.strip():
                raise ValueError(f"{field_name} must not be whitespace")
        keys: set[str] = set()
        for key, value in self.caller_metadata:
            normalized_key = key.strip().casefold()
            if not normalized_key or not value.strip():
                raise ValueError("caller metadata keys and values must not be empty")
            if normalized_key in keys:
                raise ValueError(f"duplicate caller metadata key: {key}")
            keys.add(normalized_key)


@dataclass(frozen=True)
class ResolutionRequest:
    source_text: str
    language: str = "en"
    domain_scope: tuple[str, ...] | None = None
    context: ResolutionContext = field(default_factory=ResolutionContext)

    def __post_init__(self) -> None:
        if not self.language.strip():
            raise ValueError("language must not be empty")
        if self.domain_scope is not None:
            if not self.domain_scope:
                raise ValueError("domain_scope must contain at least one domain")
            normalized_scope = tuple(item.strip().casefold() for item in self.domain_scope)
            if any(not item for item in normalized_scope):
                raise ValueError("domain_scope values must not be empty")
            if len(set(normalized_scope)) != len(normalized_scope):
                raise ValueError("domain_scope must not contain duplicates")


@dataclass(frozen=True)
class SourceDocument:
    identifier: str
    client_identifier: str
    filename: str
    media_type: str
    content_digest: str

    def __post_init__(self) -> None:
        _validate_path_safe_identifier(self.identifier, "source identifier")
        _validate_client_identifier(self.client_identifier, "client_identifier")
        if not self.filename.strip() or not self.media_type.strip():
            raise ValueError("source filename and media_type are required")
        if self.filename != self.filename.strip() or any(
            separator in self.filename for separator in ("/", "\\")
        ):
            raise ValueError("source filename must be a safe basename")
        _validate_digest(self.content_digest, "source content digest")


@dataclass(frozen=True)
class SourceSection:
    identifier: str
    source_identifier: str
    locator: str
    text: str
    content_digest: str

    def __post_init__(self) -> None:
        _validate_path_safe_identifier(self.identifier, "section identifier")
        _validate_path_safe_identifier(self.source_identifier, "source identifier")
        if not self.locator.strip() or not self.text.strip():
            raise ValueError("source section locator and text are required")
        _validate_digest(self.content_digest, "section content digest")


@dataclass(frozen=True)
class SourceEvidence:
    source_identifier: str
    section_identifier: str
    section_digest: str
    quote: str

    def __post_init__(self) -> None:
        _validate_path_safe_identifier(self.source_identifier, "source identifier")
        _validate_path_safe_identifier(self.section_identifier, "section identifier")
        _validate_digest(self.section_digest, "evidence section digest")
        if not self.quote.strip():
            raise ValueError("evidence quote is required")


@dataclass(frozen=True)
class OntologyCandidate:
    identifier: str
    kind: OntologyCandidateKind
    canonical_value: str
    grounding: ProposalGrounding
    evidence: tuple[SourceEvidence, ...] = ()
    model_confidence: float | None = None
    description: str = ""
    alternatives: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _validate_path_safe_identifier(self.identifier, "candidate identifier")
        if not self.canonical_value.strip():
            raise ValueError("candidate canonical_value is required")
        if self.grounding == ProposalGrounding.EVIDENCE_LINKED and not self.evidence:
            raise ValueError("evidence-linked candidate requires source evidence")
        _validate_optional_score(self.model_confidence, "model confidence")
        normalized = tuple(value.strip().casefold() for value in self.alternatives)
        if any(not value for value in normalized) or len(set(normalized)) != len(normalized):
            raise ValueError("candidate alternatives must be non-empty and unique")


@dataclass(frozen=True)
class TemplateProposal:
    identifier: str
    journey_identifier: str
    steps: tuple[IntentStep, ...]
    grounding: ProposalGrounding
    evidence: tuple[SourceEvidence, ...] = ()
    model_confidence: float | None = None

    def __post_init__(self) -> None:
        _validate_path_safe_identifier(self.identifier, "template proposal identifier")
        _validate_path_safe_identifier(self.journey_identifier, "journey identifier")
        if not self.steps:
            raise ValueError("template proposal requires at least one step")
        if self.grounding == ProposalGrounding.EVIDENCE_LINKED and not self.evidence:
            raise ValueError("evidence-linked template requires source evidence")
        _validate_optional_score(self.model_confidence, "model confidence")


@dataclass(frozen=True)
class PackDraft:
    identifier: str
    client_identifier: str
    pack_identifier: str
    revision: int
    status: PackDraftStatus
    content_digest: str

    def __post_init__(self) -> None:
        _validate_path_safe_identifier(self.identifier, "draft identifier")
        _validate_client_identifier(self.client_identifier, "client_identifier")
        _validate_path_safe_identifier(self.pack_identifier, "pack identifier")
        if isinstance(self.revision, bool) or not isinstance(self.revision, int) or self.revision < 1:
            raise ValueError("draft revision must be a positive integer")
        _validate_digest(self.content_digest, "draft content digest")


@dataclass(frozen=True)
class ApprovalAttestation:
    draft_identifier: str
    client_identifier: str
    revision: int
    revision_digest: str
    approver_subject: str
    occurred_at: str

    def __post_init__(self) -> None:
        _validate_path_safe_identifier(self.draft_identifier, "draft identifier")
        _validate_client_identifier(self.client_identifier, "client_identifier")
        if isinstance(self.revision, bool) or not isinstance(self.revision, int) or self.revision < 1:
            raise ValueError("attestation revision must be a positive integer")
        _validate_digest(self.revision_digest, "attested revision digest")
        if not self.approver_subject.strip() or not self.occurred_at.strip():
            raise ValueError("attestation approver and timestamp are required")


@dataclass(frozen=True)
class EvidenceReference:
    source: str
    reference: str
    value: str | None = None


@dataclass(frozen=True)
class TextCorrection:
    original: str
    corrected: str
    start: int
    end: int
    edit_distance: int
    source: str

    def __post_init__(self) -> None:
        if not self.original or not self.corrected:
            raise ValueError("text correction values must not be empty")
        if self.start < 0 or self.end <= self.start:
            raise ValueError("text correction span must be valid")
        if self.edit_distance < 1:
            raise ValueError("text correction edit distance must be positive")
        if not self.source.strip():
            raise ValueError("text correction source must not be empty")


@dataclass(frozen=True)
class TextNormalizationResult:
    original_text: str
    corrected_text: str
    corrections: tuple[TextCorrection, ...] = ()

    def __post_init__(self) -> None:
        if not self.original_text.strip() or not self.corrected_text.strip():
            raise ValueError("normalization text must not be empty")
        if (self.original_text == self.corrected_text) != (not self.corrections):
            raise ValueError("normalization corrections must match the text change")


@dataclass(frozen=True)
class RewriteCandidate:
    text: str
    confidence: float
    model: str

    def __post_init__(self) -> None:
        if not self.text.strip() or not self.model.strip():
            raise ValueError("rewrite text and model must not be empty")
        _validate_score(self.confidence, "rewrite confidence")


@dataclass(frozen=True)
class AmbiguityFinding:
    code: str
    severity: AmbiguitySeverity
    message: str
    evidence: tuple[str, ...] = ()
    evidence_refs: tuple[EvidenceReference, ...] = ()


@dataclass(frozen=True)
class IntentEntity:
    name: str
    value: str
    entity_type: str | None = None
    confidence: float | None = None
    evidence: tuple[EvidenceReference, ...] = ()

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.value.strip():
            raise ValueError("entity name and value must not be empty")
        _validate_optional_score(self.confidence, "entity confidence")


@dataclass(frozen=True)
class Precondition:
    description: str

    def __post_init__(self) -> None:
        if not self.description.strip():
            raise ValueError("precondition description must not be empty")


@dataclass(frozen=True)
class ExpectedResult:
    description: str

    def __post_init__(self) -> None:
        if not self.description.strip():
            raise ValueError("expected-result description must not be empty")


@dataclass(frozen=True)
class ExtractedIntent:
    source_text: str
    intent_mode: IntentMode
    business_action: str | None
    business_object: str | None
    expected_outcome: str | None = None
    confidence: float | None = None
    steps: tuple[str, ...] = ()
    entities: tuple[IntentEntity, ...] = ()
    preconditions: tuple[Precondition, ...] = ()
    expected_results: tuple[ExpectedResult, ...] = ()
    proposed_domain: str | None = None
    proposed_journey: str | None = None
    domain_confidence: float | None = None
    journey_confidence: float | None = None

    def __post_init__(self) -> None:
        if not self.source_text.strip():
            raise ValueError("source_text must not be empty")
        _validate_optional_score(self.confidence, "confidence")
        _validate_optional_score(self.domain_confidence, "domain_confidence")
        _validate_optional_score(self.journey_confidence, "journey_confidence")


@dataclass(frozen=True)
class ResolutionCandidate:
    identifier: str
    confidence: float
    evidence: tuple[str, ...] = ()
    evidence_refs: tuple[EvidenceReference, ...] = ()
    priority: int = 0

    def __post_init__(self) -> None:
        _validate_score(self.confidence, "candidate confidence")
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise ValueError("candidate priority must be an integer")


@dataclass(frozen=True)
class FieldSuggestion:
    field: str
    value: str
    confidence: float
    reason: str
    evidence: tuple[str, ...] = ()
    evidence_refs: tuple[EvidenceReference, ...] = ()

    def __post_init__(self) -> None:
        _validate_score(self.confidence, "suggestion confidence")


@dataclass(frozen=True)
class IntentStep:
    intent: str
    target: str | None = None
    source: str = "template"
    evidence: tuple[EvidenceReference, ...] = ()

    def __post_init__(self) -> None:
        if not self.intent.strip():
            raise ValueError("step intent must not be empty")


@dataclass(frozen=True)
class ConfidenceBreakdown:
    extraction: float
    domain: float
    journey: float
    overall: float

    def __post_init__(self) -> None:
        for name in ("extraction", "domain", "journey", "overall"):
            _validate_score(getattr(self, name), f"{name} confidence")


@dataclass(frozen=True)
class FrameworkMetadata:
    framework_version: str
    contract_version: str
    provider_name: str
    provider_version: str
    domain_packs: tuple[str, ...]
    policy: str
    client_identifier: str = ""
    configuration_digest: str = ""
    schema_version: str = ""
    confidence_strategy: str = ""


@dataclass(frozen=True)
class DecisionTraceRecord:
    sequence: int
    stage: str
    outcome: str
    evidence: tuple[str, ...] = ()
    rule_id: str = ""
    references: tuple[EvidenceReference, ...] = ()

    def __post_init__(self) -> None:
        if self.sequence < 1:
            raise ValueError("trace sequence must be positive")
        if not self.stage.strip() or not self.outcome.strip():
            raise ValueError("trace stage and outcome must not be empty")


@dataclass(frozen=True)
class ReviewRequirement:
    required: bool
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProviderFailure:
    code: str
    message: str
    retryable: bool = False


@dataclass(frozen=True)
class Phase2Handoff:
    contract_version: str
    eligible: bool
    status: ConversionStatus
    domain: str | None
    journey: str | None
    steps: tuple[IntentStep, ...] = ()
    entities: tuple[IntentEntity, ...] = ()
    preconditions: tuple[Precondition, ...] = ()
    expected_results: tuple[ExpectedResult, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class StructuredIntent:
    source_text: str
    conversion_status: ConversionStatus
    ready_for_rag_retrieval: bool
    human_review_required: bool
    domain: str | None
    journey: str | None
    steps: tuple[IntentStep, ...] = ()
    ambiguities: tuple[str, ...] = ()
    ambiguity_findings: tuple[AmbiguityFinding, ...] = ()
    warnings: tuple[str, ...] = ()
    decision_reasons: tuple[str, ...] = ()
    suggestions: tuple[FieldSuggestion, ...] = ()
    confidence: ConfidenceBreakdown | None = None
    domain_candidates: tuple[ResolutionCandidate, ...] = field(default_factory=tuple)
    journey_candidates: tuple[ResolutionCandidate, ...] = field(default_factory=tuple)
    metadata: FrameworkMetadata | None = None
    trace: tuple[DecisionTraceRecord, ...] = ()
    entities: tuple[IntentEntity, ...] = ()
    preconditions: tuple[Precondition, ...] = ()
    expected_results: tuple[ExpectedResult, ...] = ()
    review_requirement: ReviewRequirement | None = None
    provider_failure: ProviderFailure | None = None
    phase2_handoff: Phase2Handoff | None = None

    @property
    def eligible_for_automation(self) -> bool:
        return self.ready_for_rag_retrieval


@dataclass(frozen=True)
class ReviewerCorrection:
    field: str
    original_value: str | None
    corrected_value: str

    def __post_init__(self) -> None:
        if not self.field.strip() or not self.corrected_value.strip():
            raise ValueError("correction field and value are required")


@dataclass(frozen=True)
class ReviewHistoryEntry:
    sequence: int
    status: ReviewStatus
    actor_id: str
    occurred_at: str
    reason: str = ""
    corrections: tuple[ReviewerCorrection, ...] = ()

    def __post_init__(self) -> None:
        if self.sequence < 1 or not self.actor_id.strip() or not self.occurred_at.strip():
            raise ValueError("review history identity fields are required")


@dataclass(frozen=True)
class ReviewCase:
    identifier: str
    client_identifier: str
    result: StructuredIntent
    status: ReviewStatus
    created_at: str
    updated_at: str
    revision: int = 1
    history: tuple[ReviewHistoryEntry, ...] = ()
    final_result: StructuredIntent | None = None

    def __post_init__(self) -> None:
        if not all(
            value.strip()
            for value in (
                self.identifier,
                self.client_identifier,
                self.created_at,
                self.updated_at,
            )
        ):
            raise ValueError("review case identity fields are required")
        if self.revision < 1:
            raise ValueError("review revision must be positive")
        if len(self.history) != self.revision:
            raise ValueError("review history must match revision")
        if self.status == ReviewStatus.RESOLVED:
            if self.final_result is None or not self.final_result.ready_for_rag_retrieval:
                raise ValueError("resolved review case requires an eligible final result")


@dataclass(frozen=True)
class ReviewDecision:
    case_id: str
    status: ReviewStatus
    actor_id: str
    reason: str = ""
    corrections: tuple[ReviewerCorrection, ...] = ()


def _validate_score(value: float, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric")
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{label} must be between 0 and 1")


def _validate_optional_score(value: float | None, label: str) -> None:
    if value is not None:
        _validate_score(value, label)


def _validate_digest(value: str, label: str) -> None:
    if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
        raise ValueError(f"{label} must be a lowercase SHA-256 digest")


def _validate_path_safe_identifier(value: str, label: str) -> None:
    if not _CLIENT_IDENTIFIER.fullmatch(value):
        raise ValueError(f"{label} must be path-safe")
