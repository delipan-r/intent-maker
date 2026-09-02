from __future__ import annotations

from typing import Any, Mapping

from itirf.contracts import ExtractedIntent, IntentMode
from itirf.ports import IntentProvider, ProviderCapabilities

__all__ = ["IntentProvider", "MockInsuranceProvider"]


class MockInsuranceProvider:
    """Deterministic provider for exercising the Phase 1 pipeline."""

    name = "mock-insurance"
    version = "1.0.0"
    capabilities = ProviderCapabilities(
        name=name,
        version=version,
        supported_modes=frozenset(IntentMode),
        supported_languages=frozenset({"en"}),
        confidence_semantics="deterministic_heuristic",
    )

    def __init__(
        self,
        allowed_actions: tuple[str, ...] = (),
        allowed_objects: tuple[str, ...] = (),
        ontology: tuple[Mapping[str, Any], ...] = (),
        **_configuration: Any,
    ) -> None:
        self._allowed_actions = tuple(sorted(set(allowed_actions)))
        self._allowed_objects = tuple(sorted(set(allowed_objects)))
        self._ontology = tuple(ontology)

    def extract(self, text: str) -> ExtractedIntent:
        normalized = text.casefold()
        if self._allowed_actions or self._allowed_objects:
            action = self._match_choice(normalized, self._allowed_actions)
            business_object = self._match_choice(normalized, self._allowed_objects)
            signature = self._match_journey_signature(normalized)
            if signature is not None:
                action = str(signature.get("action"))
                business_object = str(signature.get("object"))
            proposed_domain = self._matching_domain(action, business_object)
            return ExtractedIntent(
                source_text=text,
                intent_mode=IntentMode.HIGH_LEVEL_JOURNEY,
                business_action=action,
                business_object=business_object,
                expected_outcome=(
                    "successful"
                    if any(term in normalized for term in ("successful", "successfully"))
                    else None
                ),
                confidence=0.95 if action and business_object else 0.70,
                proposed_domain=proposed_domain,
                domain_confidence=0.95 if proposed_domain else None,
            )
        action = None
        business_object = None

        if any(
            term in normalized for term in ("submit", "submission", "file", "create")
        ):
            action = "submit"
        if "claim" in normalized:
            business_object = "claim"

        return ExtractedIntent(
            source_text=text,
            intent_mode=IntentMode.HIGH_LEVEL_JOURNEY,
            business_action=action,
            business_object=business_object,
            expected_outcome="successful" if "successful" in normalized else None,
            confidence=0.95 if action and business_object else 0.70,
        )

    @staticmethod
    def _match_choice(text: str, choices: tuple[str, ...]) -> str | None:
        matches = [choice for choice in choices if MockInsuranceProvider._contains_choice(text, choice)]
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def _contains_choice(text: str, choice: str) -> bool:
        forms = {
            choice,
            f"{choice}s",
            f"{choice}es",
            f"{choice}ed",
            f"{choice}d",
            f"{choice}ing",
        }
        padded = f" {text} "
        return any(f" {form} " in padded for form in forms)

    def _matching_domain(
        self, action: str | None, business_object: str | None
    ) -> str | None:
        if business_object is None:
            return None
        matches = [
            str(item.get("domain"))
            for item in self._ontology
            if business_object in item.get("objects", ())
            and (action is None or action in item.get("actions", ()))
        ]
        return matches[0] if len(matches) == 1 else None

    def _match_journey_signature(self, text: str) -> Mapping[str, Any] | None:
        matches = [
            signature
            for item in self._ontology
            for signature in item.get("journey_signatures", ())
            if (
                f" {str(signature.get('journey', '')).replace('_', ' ')} "
                in f" {text} "
                or (
                    self._contains_choice(text, str(signature.get("action", "")))
                    and self._contains_choice(text, str(signature.get("object", "")))
                )
            )
        ]
        return matches[0] if len(matches) == 1 else None
