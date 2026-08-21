from typing import Mapping

from itirf.contracts import EvidenceReference, ExtractedIntent, ResolutionCandidate
from itirf.domain import DomainPack
from itirf.kernel.normalization import normalize_phrase


def rank_domains(
    extracted: ExtractedIntent, domain_packs: tuple[DomainPack, ...]
) -> tuple[ResolutionCandidate, ...]:
    normalized_text = normalize_phrase(extracted.source_text)
    tokens = set(normalized_text.split())
    candidates: list[ResolutionCandidate] = []
    proposed_pack = next(
        (
            pack
            for pack in domain_packs
            if pack.identifier == extracted.proposed_domain
        ),
        None,
    )
    if proposed_pack is not None:
        candidates.append(
            ResolutionCandidate(
                proposed_pack.identifier,
                extracted.domain_confidence or extracted.confidence or 0.5,
                ("ai_semantic_mapping",),
                (
                    EvidenceReference(
                        "configured_domain", proposed_pack.identifier, proposed_pack.version
                    ),
                ),
                proposed_pack.priority,
            )
        )
    for domain_pack in domain_packs:
        def matches(weights: Mapping[str, int]) -> list[str]:
            matched = []
            for term in weights:
                normalized_term = normalize_phrase(term)
                if not normalized_term:
                    continue
                if (
                    normalized_term in tokens
                    if " " not in normalized_term
                    else f" {normalized_term} " in f" {normalized_text} "
                ):
                    matched.append(term)
            return matched

        weighted_terms = domain_pack.vocabulary
        matched_terms = matches(weighted_terms)
        evidence_source = "vocabulary"
        if not matched_terms:
            weighted_terms = domain_pack.phrases
            matched_terms = matches(weighted_terms)
            evidence_source = "phrase"
        matched_terms.sort()
        if not matched_terms:
            continue
        matched_weights = sorted(
            (weighted_terms[term] for term in matched_terms), reverse=True
        )
        score = sum(matched_weights[:2])
        maximum = sum(sorted(weighted_terms.values(), reverse=True)[:2])
        confidence = score / maximum
        lexical_candidate = ResolutionCandidate(
            domain_pack.identifier,
            confidence,
            tuple(matched_terms),
            tuple(
                EvidenceReference(evidence_source, term, str(weighted_terms[term]))
                for term in matched_terms
            ),
            domain_pack.priority,
        )
        existing_index = next(
            (
                index
                for index, candidate in enumerate(candidates)
                if candidate.identifier == domain_pack.identifier
            ),
            None,
        )
        if existing_index is None:
            candidates.append(lexical_candidate)
        elif confidence > candidates[existing_index].confidence:
            candidates[existing_index] = lexical_candidate
    return tuple(
        sorted(
            candidates,
            key=lambda candidate: (
                -candidate.confidence,
                -candidate.priority,
                candidate.identifier,
            ),
        )
    )


def rank_journeys(
    extracted: ExtractedIntent, domain_pack: DomainPack | None
) -> tuple[ResolutionCandidate, ...]:
    if domain_pack is None:
        return ()
    if extracted.proposed_journey is not None:
        proposed = next(
            (
                journey
                for journey in domain_pack.journeys
                if journey.identifier == extracted.proposed_journey
            ),
            None,
        )
        if (
            proposed is None
            or proposed.action != extracted.business_action
            or proposed.business_object != extracted.business_object
        ):
            return ()
        return (
            ResolutionCandidate(
                proposed.identifier,
                extracted.journey_confidence or extracted.confidence or 0.5,
                ("ai_semantic_mapping", "validated_signature"),
                (
                    EvidenceReference(
                        "configured_journey", proposed.identifier, proposed.action
                    ),
                    EvidenceReference(
                        "journey_signature", proposed.identifier, proposed.business_object
                    ),
                ),
                proposed.priority,
            ),
        )
    return tuple(sorted((
        ResolutionCandidate(
            journey.identifier,
            1.0,
            ("action", "business_object"),
            (
                EvidenceReference("journey_signature", journey.identifier, journey.action),
                EvidenceReference(
                    "journey_signature", journey.identifier, journey.business_object
                ),
            ),
            journey.priority,
        )
        for journey in domain_pack.journeys
        if journey.action == extracted.business_action
        and journey.business_object == extracted.business_object
    ), key=lambda candidate: (-candidate.priority, candidate.identifier)))


def find_domain(
    domain_packs: tuple[DomainPack, ...], identifier: str | None
) -> DomainPack | None:
    return next(
        (pack for pack in domain_packs if pack.identifier == identifier), None
    )