from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from threading import RLock
from typing import Callable, Mapping

from itirf.audit import AuditEvent, AuditSink
from itirf.configuration import load_domain_pack
from itirf.contracts import (
    ApprovalAttestation,
    ClientPrincipal,
    IntentMode,
    IntentStep,
    OntologyCandidate,
    OntologyCandidateKind,
    PackDraft,
    PackDraftStatus,
    ProposalGrounding,
    SourceDocument,
    SourceEvidence,
    SourceSection,
    TemplateProposal,
    authorize_principal,
)
from itirf.domain import DomainFixture, DomainPack, EntityDefinition, JourneyDefinition
from itirf.ingestion import IngestedSource
from itirf.onboarding import transition_pack_draft
from itirf.ports.ontology_provider import OntologyProposalBatch
from itirf.ports.review import ReviewConflictError


_SEMANTIC_VERSION = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")


def _digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()


@dataclass(frozen=True)
class DraftAlias:
    phrase: str
    target: str
    confidence: float

    def __post_init__(self) -> None:
        if not self.phrase.strip() or not self.target.strip():
            raise ValueError("draft alias phrase and target are required")
        if isinstance(self.confidence, bool) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("draft alias confidence must be in [0,1]")


@dataclass(frozen=True)
class PackDefinition:
    identifier: str
    version: str
    description: str
    vocabulary: tuple[tuple[str, int], ...]
    journeys: tuple[JourneyDefinition, ...]
    action_aliases: tuple[DraftAlias, ...] = ()
    object_aliases: tuple[DraftAlias, ...] = ()
    phrases: tuple[tuple[str, int], ...] = ()
    entities: tuple[EntityDefinition, ...] = ()
    fixtures: tuple[DomainFixture, ...] = ()
    contract_version: str = "1.6.0"
    priority: int = 0

    def __post_init__(self) -> None:
        if not self.identifier.strip() or not self.version.strip():
            raise ValueError("pack definition identifier and version are required")
        if not _SEMANTIC_VERSION.fullmatch(self.version):
            raise ValueError("pack definition version must use MAJOR.MINOR.PATCH")
        if not self.vocabulary or not self.journeys:
            raise ValueError("pack definition requires vocabulary and journeys")
        if len({term.casefold() for term, _ in self.vocabulary}) != len(self.vocabulary):
            raise ValueError("pack definition vocabulary must be unique")
        if any(not term.strip() or isinstance(weight, bool) or weight <= 0 for term, weight in self.vocabulary):
            raise ValueError("pack definition vocabulary requires positive weights")
        journey_ids = {journey.identifier for journey in self.journeys}
        if len(journey_ids) != len(self.journeys):
            raise ValueError("pack definition journey identifiers must be unique")
        template_ids = tuple(journey.template_id for journey in self.journeys)
        if any(not identifier.strip() for identifier in template_ids):
            raise ValueError("pack definition journeys require template identifiers")

    @property
    def content_digest(self) -> str:
        return _digest(asdict(self))


@dataclass(frozen=True)
class PackDraftAggregate:
    draft: PackDraft
    sources: tuple[SourceDocument, ...] = ()
    sections: tuple[SourceSection, ...] = ()
    proposals: OntologyProposalBatch | None = None
    definition: PackDefinition | None = None
    approvals: tuple[ApprovalAttestation, ...] = ()

    def __post_init__(self) -> None:
        if any(source.client_identifier != self.draft.client_identifier for source in self.sources):
            raise PermissionError("draft source belongs to another client")
        source_ids = {source.identifier for source in self.sources}
        if any(section.source_identifier not in source_ids for section in self.sections):
            raise ValueError("draft section references an unknown source")
        if any(
            approval.client_identifier != self.draft.client_identifier
            or approval.draft_identifier != self.draft.identifier
            or approval.revision != self.draft.revision
            or approval.revision_digest != self.draft.content_digest
            for approval in self.approvals
        ):
            raise ValueError("draft approval does not match the current revision")


class InMemoryPackDraftRepository:
    def __init__(self, client_identifier: str) -> None:
        self._client_identifier = client_identifier
        self._items: dict[str, PackDraftAggregate] = {}
        self._lock = RLock()

    def create(self, aggregate: PackDraftAggregate) -> None:
        self._verify(aggregate)
        with self._lock:
            if aggregate.draft.identifier in self._items:
                raise ReviewConflictError(f"duplicate pack draft: {aggregate.draft.identifier}")
            self._items[aggregate.draft.identifier] = aggregate

    def get(self, identifier: str) -> PackDraftAggregate:
        with self._lock:
            try:
                return self._items[identifier]
            except KeyError as error:
                raise KeyError(f"unknown pack draft: {identifier}") from error

    def list(self) -> tuple[PackDraftAggregate, ...]:
        with self._lock:
            return tuple(self._items[key] for key in sorted(self._items))

    def save(self, aggregate: PackDraftAggregate, expected_revision: int) -> None:
        self._verify(aggregate)
        with self._lock:
            current = self.get(aggregate.draft.identifier)
            if current.draft.revision != expected_revision:
                raise ReviewConflictError("stale pack draft revision")
            if aggregate.draft.revision not in {expected_revision, expected_revision + 1}:
                raise ReviewConflictError("pack draft revision may increment only once")
            self._items[aggregate.draft.identifier] = aggregate

    def _verify(self, aggregate: PackDraftAggregate) -> None:
        if aggregate.draft.client_identifier != self._client_identifier:
            raise PermissionError("pack draft client does not match repository binding")


class JsonPackDraftRepository(InMemoryPackDraftRepository):
    def __init__(self, path: str | Path, client_identifier: str) -> None:
        super().__init__(client_identifier)
        self._path = Path(path)
        if self._path.exists():
            try:
                for item in json.loads(self._path.read_text(encoding="utf-8")):
                    super().create(_aggregate_from_mapping(item))
            except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
                raise ValueError(f"corrupted pack draft repository: {self._path}") from error

    def create(self, aggregate: PackDraftAggregate) -> None:
        super().create(aggregate)
        self._flush()

    def save(self, aggregate: PackDraftAggregate, expected_revision: int) -> None:
        super().save(aggregate, expected_revision)
        self._flush()

    def _flush(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(self._path.suffix + ".tmp")
        temporary.write_text(
            json.dumps([asdict(item) for item in self.list()], sort_keys=True),
            encoding="utf-8",
        )
        try:
            temporary.chmod(0o600)
        except OSError:
            pass
        os.replace(temporary, self._path)


class OntologyReviewService:
    def __init__(
        self,
        repository: InMemoryPackDraftRepository,
        client_identifier: str,
        principal: ClientPrincipal,
        *,
        now: Callable[[], str] | None = None,
        audit_sink: AuditSink | None = None,
    ) -> None:
        authorize_principal(principal, client_identifier, "ontology-curator")
        self._repository = repository
        self._client_identifier = client_identifier
        self._principal = principal
        self._now = now or (lambda: datetime.now(timezone.utc).isoformat())
        self._audit = audit_sink

    def create(
        self, identifier: str, pack_identifier: str, sources: tuple[IngestedSource, ...]
    ) -> PackDraftAggregate:
        if not sources:
            raise ValueError("pack draft requires at least one ingested source")
        documents = tuple(source.document for source in sources)
        sections = tuple(section for source in sources for section in source.sections)
        digest = _digest({"sources": [asdict(source) for source in documents], "sections": [asdict(section) for section in sections]})
        draft = PackDraft(identifier, self._client_identifier, pack_identifier, 1, PackDraftStatus.INGESTED, digest)
        aggregate = PackDraftAggregate(draft, documents, sections)
        self._repository.create(aggregate)
        self._emit("pack_draft.created", identifier)
        return aggregate

    def record_proposals(
        self, identifier: str, proposals: OntologyProposalBatch
    ) -> PackDraftAggregate:
        current = self._repository.get(identifier)
        if current.draft.status != PackDraftStatus.INGESTED:
            raise ValueError("pack draft must be ingested before extraction")
        extracted = transition_pack_draft(current.draft, PackDraftStatus.EXTRACTED)
        in_review = transition_pack_draft(extracted, PackDraftStatus.IN_REVIEW)
        aggregate = replace(current, draft=in_review, proposals=proposals)
        self._repository.save(aggregate, current.draft.revision)
        self._emit("pack_draft.extracted", identifier)
        return aggregate

    def set_definition(self, identifier: str, definition: PackDefinition) -> PackDraftAggregate:
        current = self._repository.get(identifier)
        if current.draft.status not in {PackDraftStatus.IN_REVIEW, PackDraftStatus.CHANGES_REQUIRED}:
            raise ValueError("pack definition may be edited only in review")
        if definition.identifier != current.draft.pack_identifier:
            raise ValueError("pack definition identifier does not match draft")
        digest = definition.content_digest
        if current.draft.status == PackDraftStatus.CHANGES_REQUIRED:
            draft = transition_pack_draft(
                current.draft, PackDraftStatus.IN_REVIEW, content_digest=digest
            )
        else:
            if digest == current.draft.content_digest:
                raise ValueError("pack definition revision must change content")
            draft = replace(
                current.draft,
                revision=current.draft.revision + 1,
                content_digest=digest,
            )
        aggregate = replace(current, draft=draft, definition=definition, approvals=())
        self._repository.save(aggregate, current.draft.revision)
        self._emit("pack_draft.revised", identifier)
        return aggregate

    def approve(self, identifier: str) -> PackDraftAggregate:
        authorize_principal(self._principal, self._client_identifier, "ontology-approver")
        current = self._repository.get(identifier)
        if current.definition is None:
            raise ValueError("pack draft requires a reviewed definition")
        if current.draft.status not in {PackDraftStatus.IN_REVIEW, PackDraftStatus.FIRST_APPROVED}:
            raise ValueError("pack draft is not awaiting approval")
        if any(item.approver_subject == self._principal.subject for item in current.approvals):
            raise PermissionError("second approval requires a distinct approver")
        target = (
            PackDraftStatus.FIRST_APPROVED
            if current.draft.status == PackDraftStatus.IN_REVIEW
            else PackDraftStatus.SECOND_APPROVED
        )
        draft = transition_pack_draft(current.draft, target)
        attestation = ApprovalAttestation(
            draft.identifier,
            draft.client_identifier,
            draft.revision,
            draft.content_digest,
            self._principal.subject,
            self._now(),
        )
        aggregate = replace(current, draft=draft, approvals=current.approvals + (attestation,))
        self._repository.save(aggregate, current.draft.revision)
        self._emit("pack_draft.approved", identifier)
        return aggregate

    def require_changes(self, identifier: str) -> PackDraftAggregate:
        current = self._repository.get(identifier)
        if current.draft.status not in {
            PackDraftStatus.IN_REVIEW,
            PackDraftStatus.FIRST_APPROVED,
            PackDraftStatus.SECOND_APPROVED,
        }:
            raise ValueError("pack draft cannot be returned for changes")
        draft = transition_pack_draft(current.draft, PackDraftStatus.CHANGES_REQUIRED)
        aggregate = replace(current, draft=draft, approvals=())
        self._repository.save(aggregate, current.draft.revision)
        self._emit("pack_draft.changes_required", identifier)
        return aggregate

    def validate(self, identifier: str, output_directory: str | Path) -> tuple[PackDraftAggregate, DomainPack]:
        current = self._repository.get(identifier)
        if current.draft.status != PackDraftStatus.SECOND_APPROVED or current.definition is None:
            raise ValueError("pack draft requires two approvals before validation")
        pack = compile_pack_definition(current.definition, output_directory)
        draft = transition_pack_draft(current.draft, PackDraftStatus.VALIDATED)
        aggregate = replace(current, draft=draft)
        self._repository.save(aggregate, current.draft.revision)
        self._emit("pack_draft.validated", identifier, pack.content_digest)
        return aggregate, pack

    def _emit(self, action: str, resource: str, integrity_reference: str = "") -> None:
        if self._audit is not None:
            self._audit.emit(
                AuditEvent(
                    self._client_identifier,
                    self._principal.subject,
                    action,
                    resource,
                    self._now(),
                    "succeeded",
                    integrity_reference,
                )
            )


def definition_from_domain_pack(pack: DomainPack, version: str | None = None) -> PackDefinition:
    return PackDefinition(
        identifier=pack.identifier,
        version=version or pack.version,
        description=pack.description,
        vocabulary=tuple(sorted(pack.vocabulary.items())),
        journeys=pack.journeys,
        action_aliases=tuple(DraftAlias(phrase, target, confidence) for phrase, (target, confidence) in sorted(pack.action_aliases.items())),
        object_aliases=tuple(DraftAlias(phrase, target, confidence) for phrase, (target, confidence) in sorted(pack.object_aliases.items())),
        phrases=tuple(sorted(pack.phrases.items())),
        entities=tuple(pack.entity_definitions[key] for key in sorted(pack.entity_definitions)),
        fixtures=pack.fixtures,
        contract_version=pack.contract_version,
        priority=pack.priority,
    )


def pack_definition_to_mapping(definition: PackDefinition) -> dict[str, object]:
    return asdict(definition)


def pack_definition_from_mapping(value: Mapping[str, object]) -> PackDefinition:
    allowed = {
        "identifier", "version", "description", "vocabulary", "journeys",
        "action_aliases", "object_aliases", "phrases", "entities", "fixtures",
        "contract_version", "priority",
    }
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ValueError(f"unknown pack definition fields: {', '.join(unknown)}")
    try:
        return _definition_from_mapping(dict(value))
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"invalid pack definition: {error}") from error


def compare_proposals_to_definition(
    proposals: OntologyProposalBatch, definition: PackDefinition
) -> dict[str, dict[str, tuple[str, ...]]]:
    approved = {
        OntologyCandidateKind.DOMAIN: (definition.identifier,),
        OntologyCandidateKind.JOURNEY: tuple(item.identifier for item in definition.journeys),
        OntologyCandidateKind.ACTION: tuple(item.action for item in definition.journeys),
        OntologyCandidateKind.BUSINESS_OBJECT: tuple(
            item.business_object for item in definition.journeys
        ),
        OntologyCandidateKind.ALIAS: tuple(
            item.phrase for item in definition.action_aliases + definition.object_aliases
        ),
        OntologyCandidateKind.ENTITY: tuple(item.name for item in definition.entities),
        OntologyCandidateKind.EXAMPLE: tuple(
            example for item in definition.journeys for example in item.examples
        ),
        OntologyCandidateKind.FIXTURE: tuple(item.text for item in definition.fixtures),
    }
    result: dict[str, dict[str, tuple[str, ...]]] = {}
    for kind in OntologyCandidateKind:
        proposed_values = {
            item.canonical_value.casefold(): item.canonical_value
            for item in proposals.candidates
            if item.kind == kind
        }
        approved_values = {item.casefold(): item for item in approved[kind]}
        shared = proposed_values.keys() & approved_values.keys()
        result[kind.value] = {
            "accepted": tuple(sorted(approved_values[key] for key in shared)),
            "rejected": tuple(
                sorted(proposed_values[key] for key in proposed_values.keys() - shared)
            ),
            "added_by_sme": tuple(
                sorted(approved_values[key] for key in approved_values.keys() - shared)
            ),
        }
    return result


def compile_pack_definition(definition: PackDefinition, directory: str | Path) -> DomainPack:
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    manifest = {
        "identifier": definition.identifier,
        "version": definition.version,
        "contract_version": definition.contract_version,
        "priority": definition.priority,
        "description": definition.description,
        "action_aliases": {
            item.phrase: {"action": item.target, "confidence": item.confidence}
            for item in sorted(definition.action_aliases, key=lambda item: item.phrase)
        },
        "object_aliases": {
            item.phrase: {"business_object": item.target, "confidence": item.confidence}
            for item in sorted(definition.object_aliases, key=lambda item: item.phrase)
        },
    }
    journeys = [
        {
            "identifier": journey.identifier,
            "action": journey.action,
            "business_object": journey.business_object,
            "description": journey.description,
            "examples": list(journey.examples),
            "template": journey.template_id,
            "priority": journey.priority,
            "required_entities": list(journey.required_entities),
            "optional_entities": list(journey.optional_entities),
        }
        for journey in sorted(definition.journeys, key=lambda item: item.identifier)
    ]
    templates = {
        journey.template_id: [
            {key: value for key, value in {"intent": step.intent, "target": step.target}.items() if value is not None}
            for step in journey.steps
        ]
        for journey in sorted(definition.journeys, key=lambda item: item.template_id)
    }
    entities = [
        {"name": item.name, "type": item.entity_type, "description": item.description}
        for item in sorted(definition.entities, key=lambda item: item.name)
    ]
    fixtures = [
        {
            "text": item.text,
            "expected_journey": item.expected_journey,
            "business_action": item.business_action,
            "business_object": item.business_object,
            "intent_mode": item.intent_mode.value,
        }
        for item in definition.fixtures
    ]
    files = {
        "manifest.json": manifest,
        "vocabulary.json": dict(sorted(definition.vocabulary)),
        "business_journeys.json": journeys,
        "step_templates.json": templates,
        "phrases.json": dict(sorted(definition.phrases)),
        "entities.json": entities,
        "fixtures.json": fixtures,
    }
    for filename, value in files.items():
        temporary = root / f"{filename}.tmp"
        temporary.write_text(
            json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, root / filename)
    return load_domain_pack(root)


def _aggregate_from_mapping(value: dict[str, object]) -> PackDraftAggregate:
    draft_value = value["draft"]
    if not isinstance(draft_value, dict):
        raise TypeError("draft must be an object")
    draft = PackDraft(
        draft_value["identifier"],
        draft_value["client_identifier"],
        draft_value["pack_identifier"],
        draft_value["revision"],
        PackDraftStatus(draft_value["status"]),
        draft_value["content_digest"],
    )
    sources = tuple(SourceDocument(**item) for item in value.get("sources", ()))
    sections = tuple(SourceSection(**item) for item in value.get("sections", ()))
    approvals = tuple(ApprovalAttestation(**item) for item in value.get("approvals", ()))
    proposal_value = value.get("proposals")
    proposals = _proposal_batch_from_mapping(proposal_value) if isinstance(proposal_value, dict) else None
    definition_value = value.get("definition")
    definition = pack_definition_from_mapping(definition_value) if isinstance(definition_value, dict) else None
    return PackDraftAggregate(draft, sources, sections, proposals, definition, approvals)


def _proposal_batch_from_mapping(value: dict[str, object]) -> OntologyProposalBatch:
    def evidence(values: list[dict[str, object]]) -> tuple[SourceEvidence, ...]:
        return tuple(SourceEvidence(**item) for item in values)

    candidates = tuple(
        OntologyCandidate(
            item["identifier"],
            OntologyCandidateKind(item["kind"]),
            item["canonical_value"],
            ProposalGrounding(item["grounding"]),
            evidence(item.get("evidence", [])),
            item.get("model_confidence"),
            item.get("description", ""),
            tuple(item.get("alternatives", ())),
        )
        for item in value.get("candidates", ())
    )
    templates = tuple(
        TemplateProposal(
            item["identifier"],
            item["journey_identifier"],
            tuple(IntentStep(**step) for step in item["steps"]),
            ProposalGrounding(item["grounding"]),
            evidence(item.get("evidence", [])),
            item.get("model_confidence"),
        )
        for item in value.get("templates", ())
    )
    return OntologyProposalBatch(
        candidates,
        templates,
        value["provider_name"],
        value["provider_version"],
    )


def _definition_from_mapping(value: dict[str, object]) -> PackDefinition:
    journeys = tuple(
        JourneyDefinition(
            identifier=item["identifier"],
            action=item["action"],
            business_object=item["business_object"],
            steps=tuple(IntentStep(**step) for step in item["steps"]),
            required_entities=tuple(item.get("required_entities", ())),
            optional_entities=tuple(item.get("optional_entities", ())),
            template_id=item.get("template_id", ""),
            priority=item.get("priority", 0),
            description=item.get("description", ""),
            examples=tuple(item.get("examples", ())),
        )
        for item in value["journeys"]
    )
    return PackDefinition(
        identifier=value["identifier"],
        version=value["version"],
        description=value.get("description", ""),
        vocabulary=tuple(tuple(item) for item in value["vocabulary"]),
        journeys=journeys,
        action_aliases=tuple(DraftAlias(**item) for item in value.get("action_aliases", ())),
        object_aliases=tuple(DraftAlias(**item) for item in value.get("object_aliases", ())),
        phrases=tuple(tuple(item) for item in value.get("phrases", ())),
        entities=tuple(EntityDefinition(**item) for item in value.get("entities", ())),
        fixtures=tuple(
            DomainFixture(
                item["text"], item["expected_journey"], item["business_action"],
                item["business_object"], IntentMode(item.get("intent_mode", "HIGH_LEVEL_JOURNEY"))
            )
            for item in value.get("fixtures", ())
        ),
        contract_version=value.get("contract_version", "1.6.0"),
        priority=value.get("priority", 0),
    )