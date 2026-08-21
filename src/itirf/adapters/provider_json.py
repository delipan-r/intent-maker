from __future__ import annotations

from typing import Any, Mapping

from itirf.contracts import (
    ExpectedResult,
    ExtractedIntent,
    IntentEntity,
    IntentMode,
    Precondition,
)
from itirf.ports import MalformedProviderOutputError


def extracted_intent_from_mapping(
    value: Mapping[str, Any], source_text: str
) -> ExtractedIntent:
    try:
        mode = IntentMode(value["intent_mode"])
        entities = tuple(
            IntentEntity(
                name=item["name"],
                value=item["value"],
                entity_type=item.get("entity_type"),
                confidence=item.get("confidence"),
            )
            for item in value.get("entities", [])
        )
        preconditions = tuple(
            Precondition(item if isinstance(item, str) else item["description"])
            for item in value.get("preconditions", [])
        )
        expected_results = tuple(
            ExpectedResult(item if isinstance(item, str) else item["description"])
            for item in value.get("expected_results", [])
        )
        return ExtractedIntent(
            source_text=source_text,
            intent_mode=mode,
            business_action=value.get("business_action"),
            business_object=value.get("business_object"),
            expected_outcome=value.get("expected_outcome"),
            confidence=value.get("confidence"),
            steps=tuple(value.get("steps", [])),
            entities=entities,
            preconditions=preconditions,
            expected_results=expected_results,
            proposed_domain=value.get("proposed_domain"),
            proposed_journey=value.get("proposed_journey"),
            domain_confidence=value.get("domain_confidence"),
            journey_confidence=value.get("journey_confidence"),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise MalformedProviderOutputError(
            f"invalid extracted-intent payload: {error}"
        ) from error