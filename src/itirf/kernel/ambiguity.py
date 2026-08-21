import re

from itirf.contracts import (
    AmbiguityFinding,
    AmbiguitySeverity,
    EvidenceReference,
    ExtractedIntent,
    IntentMode,
    ResolutionCandidate,
)
from itirf.domain import DomainPack
from itirf.kernel.expansion import expand_journey
from itirf.kernel.normalization import normalize_step
from itirf.policy import DecisionPolicy


def evaluate_ambiguities(
    extracted: ExtractedIntent,
    domain_candidates: tuple[ResolutionCandidate, ...],
    journey_candidates: tuple[ResolutionCandidate, ...],
    selected_domain: DomainPack | None,
    policy: DecisionPolicy,
) -> tuple[AmbiguityFinding, ...]:
    findings: list[AmbiguityFinding] = []

    def add(
        code: str,
        message: str,
        *evidence: str,
        severity: AmbiguitySeverity = AmbiguitySeverity.HARD,
        source: str = "ambiguity_rule",
    ) -> None:
        configured_severity = policy.ambiguity_severities.get(code)
        if configured_severity is not None:
            severity = AmbiguitySeverity(configured_severity)
        findings.append(
            AmbiguityFinding(
                code,
                severity,
                message,
                tuple(evidence),
                tuple(EvidenceReference(source, code, item) for item in evidence),
            )
        )

    requires_signature = extracted.intent_mode in (
        IntentMode.HIGH_LEVEL_JOURNEY,
        IntentMode.MIXED,
    )
    if requires_signature and not extracted.business_action:
        add("MISSING_BUSINESS_ACTION", "Business action is required")
    if requires_signature and not extracted.business_object:
        add("MISSING_BUSINESS_OBJECT", "Business object is required")
    requires_steps = (
        extracted.intent_mode == IntentMode.DETAILED_PROCEDURAL
        and policy.require_detailed_steps
    ) or (
        extracted.intent_mode == IntentMode.MIXED and policy.require_mixed_steps
    )
    if requires_steps and not extracted.steps:
        add(
            "MISSING_PROCEDURAL_STEPS",
            f"{extracted.intent_mode.value} requires supplied steps",
        )
    if extracted.confidence is None:
        add("MISSING_EXTRACTION_CONFIDENCE", "Provider confidence is required")
    if len(domain_candidates) > 1 and (
        domain_candidates[0].confidence - domain_candidates[1].confidence
        < policy.domain_candidate_margin
    ) and domain_candidates[0].priority == domain_candidates[1].priority:
        add(
            "MULTIPLE_DOMAIN_MATCH",
            "Top domain candidates are too close",
            domain_candidates[0].identifier,
            domain_candidates[1].identifier,
        )
    if (
        len(journey_candidates) > 1
        and journey_candidates[0].priority == journey_candidates[1].priority
    ):
        add(
            "MULTIPLE_JOURNEY_MATCH",
            "Multiple journeys match the extracted signature",
            *(candidate.identifier for candidate in journey_candidates),
        )
    normalized = extracted.source_text.casefold()
    if extracted.business_action and re.search(
        rf"\b(?:do not|don't|must not|never)\b[^.]*\b{re.escape(extracted.business_action)}\w*\b",
        normalized,
    ):
        add("CONFLICTING_INTENT", "Extracted action is explicitly negated", extracted.business_action)

    selected_journey = next(
        (
            journey
            for journey in selected_domain.journeys
            if journey.identifier == (journey_candidates[0].identifier if journey_candidates else None)
        ),
        None,
    ) if selected_domain else None
    entity_names = {entity.name.casefold() for entity in extracted.entities}
    if selected_journey:
        missing_entities = tuple(
            entity for entity in selected_journey.required_entities
            if entity.casefold() not in entity_names
        )
        if missing_entities:
            add(
                "MISSING_REQUIRED_ENTITY",
                "Journey-required entities are missing",
                *missing_entities,
                source="journey_signature",
            )

    if extracted.intent_mode == IntentMode.MIXED and extracted.steps:
        generated = expand_journey(
            journey_candidates[0].identifier if journey_candidates else None,
            selected_domain,
        )
        for provided in extracted.steps:
            if not re.search(r"\b(?:do not|don't|must not|never)\b", provided.casefold()):
                continue
            normalized_provided = normalize_step(provided)
            for step in generated:
                terms = normalize_step(f"{step.intent} {step.target or ''}").split()
                if any(term in normalized_provided.split() for term in terms):
                    add(
                        "PROCEDURAL_TEMPLATE_CONFLICT",
                        "A supplied step conflicts with the configured journey template",
                        provided,
                        step.intent,
                        source="journey_template",
                    )
                    break

    if len(extracted.source_text.split()) < 3:
        add(
            "INSUFFICIENT_DETAIL",
            "Source text contains too little detail for reliable interpretation",
            extracted.source_text,
            severity=AmbiguitySeverity.SOFT,
        )
    return tuple(findings)