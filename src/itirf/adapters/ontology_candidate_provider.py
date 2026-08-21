from __future__ import annotations

from dataclasses import replace
import hashlib
from typing import Any, Mapping, Protocol

from itirf.contracts import (
    IntentStep,
    OntologyCandidate,
    OntologyCandidateKind,
    ProposalGrounding,
    SourceEvidence,
    SourceSection,
    TemplateProposal,
)
from itirf.ports import MalformedProviderOutputError
from itirf.ports.ontology_provider import OntologyProposalBatch
from itirf.ports.provider import IntentProvider


class OntologyStructuredExtractor(Protocol):
    def extract(
        self, sections: tuple[SourceSection, ...], schema: Mapping[str, Any]
    ) -> Mapping[str, Any]: ...


class StructuredOntologyCandidateProvider:
    name = "structured-ontology"
    version = "1.0.0"
    _ROOT_FIELDS = frozenset({"candidates", "templates"})
    _CANDIDATE_FIELDS = frozenset(
        {
            "identifier",
            "kind",
            "canonical_value",
            "grounding",
            "evidence",
            "model_confidence",
            "description",
            "alternatives",
        }
    )
    _TEMPLATE_FIELDS = frozenset(
        {
            "identifier",
            "journey_identifier",
            "steps",
            "grounding",
            "evidence",
            "model_confidence",
        }
    )
    schema = {
        "candidates": {
            "identifier": "path-safe unique identifier",
            "kind": tuple(item.value for item in OntologyCandidateKind),
            "canonical_value": "proposed canonical ontology value",
            "grounding": tuple(item.value for item in ProposalGrounding),
            "evidence": "section_identifier and exact quote entries",
        },
        "templates": {
            "identifier": "path-safe unique identifier",
            "journey_identifier": "candidate journey identifier",
            "steps": "ordered intent and optional target entries",
            "grounding": tuple(item.value for item in ProposalGrounding),
            "evidence": "section_identifier and exact quote entries",
        },
    }

    def __init__(self, extractor: OntologyStructuredExtractor) -> None:
        self._extractor = extractor

    def propose(self, sections: tuple[SourceSection, ...]) -> OntologyProposalBatch:
        if not sections:
            raise ValueError("ontology extraction requires source sections")
        section_ids = tuple(section.identifier for section in sections)
        if len(set(section_ids)) != len(section_ids):
            raise ValueError("source section identifiers must be unique")
        payload = self._extractor.extract(sections, self.schema)
        if not isinstance(payload, Mapping):
            raise MalformedProviderOutputError("ontology provider output must be an object")
        try:
            self._reject_unknown(payload, self._ROOT_FIELDS, "ontology output")
            section_map = {section.identifier: section for section in sections}
            raw_candidates = payload.get("candidates", ())
            raw_templates = payload.get("templates", ())
            if not isinstance(raw_candidates, (list, tuple)) or not isinstance(raw_templates, (list, tuple)):
                raise TypeError("candidates and templates must be arrays")
            candidates = tuple(
                self._candidate(item, section_map) for item in raw_candidates
            )
            templates = tuple(
                self._template(item, section_map) for item in raw_templates
            )
            return OntologyProposalBatch(candidates, templates, self.name, self.version)
        except (KeyError, TypeError, ValueError) as error:
            raise MalformedProviderOutputError(
                f"invalid ontology provider output: {error}"
            ) from error

    def _candidate(
        self, value: Any, sections: Mapping[str, SourceSection]
    ) -> OntologyCandidate:
        if not isinstance(value, Mapping):
            raise TypeError("candidate must be an object")
        self._reject_unknown(value, self._CANDIDATE_FIELDS, "candidate")
        grounding = ProposalGrounding(value["grounding"])
        return OntologyCandidate(
            identifier=str(value["identifier"]),
            kind=OntologyCandidateKind(value["kind"]),
            canonical_value=str(value["canonical_value"]),
            grounding=grounding,
            evidence=self._evidence(value.get("evidence", ()), sections),
            model_confidence=value.get("model_confidence"),
            description=str(value.get("description", "")),
            alternatives=tuple(str(item) for item in value.get("alternatives", ())),
        )

    def _template(
        self, value: Any, sections: Mapping[str, SourceSection]
    ) -> TemplateProposal:
        if not isinstance(value, Mapping):
            raise TypeError("template must be an object")
        self._reject_unknown(value, self._TEMPLATE_FIELDS, "template")
        raw_steps = value["steps"]
        if not isinstance(raw_steps, (list, tuple)):
            raise TypeError("template steps must be an array")
        steps = []
        for raw_step in raw_steps:
            if not isinstance(raw_step, Mapping):
                raise TypeError("template step must be an object")
            self._reject_unknown(raw_step, frozenset({"intent", "target"}), "template step")
            steps.append(IntentStep(str(raw_step["intent"]), raw_step.get("target"), "ai-draft"))
        return TemplateProposal(
            identifier=str(value["identifier"]),
            journey_identifier=str(value["journey_identifier"]),
            steps=tuple(steps),
            grounding=ProposalGrounding(value["grounding"]),
            evidence=self._evidence(value.get("evidence", ()), sections),
            model_confidence=value.get("model_confidence"),
        )

    @staticmethod
    def _evidence(
        values: Any, sections: Mapping[str, SourceSection]
    ) -> tuple[SourceEvidence, ...]:
        if not isinstance(values, (list, tuple)):
            raise TypeError("evidence must be an array")
        evidence = []
        for value in values:
            if not isinstance(value, Mapping) or set(value) != {"section_identifier", "quote"}:
                raise ValueError("evidence requires section_identifier and quote")
            identifier = str(value["section_identifier"])
            section = sections.get(identifier)
            if section is None:
                raise ValueError(f"unknown evidence section: {identifier}")
            quote = str(value["quote"]).strip()
            if quote.casefold() not in section.text.casefold():
                raise ValueError(f"evidence quote is not present in section: {identifier}")
            evidence.append(
                SourceEvidence(
                    section.source_identifier,
                    section.identifier,
                    section.content_digest,
                    quote,
                )
            )
        return tuple(evidence)

    @staticmethod
    def _reject_unknown(
        value: Mapping[str, Any], allowed: frozenset[str], label: str
    ) -> None:
        unknown = sorted(set(value) - allowed)
        if unknown:
            raise ValueError(f"unknown {label} fields: {', '.join(unknown)}")


class _RecordedOntologyExtractor:
    def __init__(self, value: Mapping[str, Any]) -> None:
        self._value = value

    def extract(
        self, sections: tuple[SourceSection, ...], schema: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        return self._value


def ontology_proposals_from_mapping(
    value: Mapping[str, Any], sections: tuple[SourceSection, ...]
) -> OntologyProposalBatch:
    return StructuredOntologyCandidateProvider(
        _RecordedOntologyExtractor(value)
    ).propose(sections)


class GLiNER2OntologyCandidateProvider:
    name = "gliner2-ontology"
    version = "1.0.0"

    def __init__(self, intent_provider: IntentProvider) -> None:
        self._intent_provider = intent_provider

    def propose(self, sections: tuple[SourceSection, ...]) -> OntologyProposalBatch:
        if not sections:
            raise ValueError("ontology extraction requires source sections")
        collected: dict[tuple[OntologyCandidateKind, str], OntologyCandidate] = {}
        fields = (
            (OntologyCandidateKind.DOMAIN, "proposed_domain", "domain_confidence"),
            (OntologyCandidateKind.JOURNEY, "proposed_journey", "journey_confidence"),
            (OntologyCandidateKind.ACTION, "business_action", "confidence"),
            (OntologyCandidateKind.BUSINESS_OBJECT, "business_object", "confidence"),
        )
        for section in sections:
            extracted = self._intent_provider.extract(section.text)
            evidence = SourceEvidence(
                section.source_identifier,
                section.identifier,
                section.content_digest,
                section.text,
            )
            for kind, value_field, confidence_field in fields:
                value = getattr(extracted, value_field)
                if value is None or not value.strip():
                    continue
                key = (kind, value.casefold())
                existing = collected.get(key)
                if existing is not None:
                    collected[key] = replace(
                        existing, evidence=existing.evidence + (evidence,)
                    )
                    continue
                identifier = hashlib.sha256(
                    f"{kind.value}:{value.casefold()}".encode()
                ).hexdigest()[:24]
                collected[key] = OntologyCandidate(
                    f"candidate-{identifier}",
                    kind,
                    value,
                    ProposalGrounding.EVIDENCE_LINKED,
                    (evidence,),
                    getattr(extracted, confidence_field),
                )
        return OntologyProposalBatch(
            tuple(sorted(collected.values(), key=lambda item: item.identifier)),
            (),
            self.name,
            self.version,
        )