from __future__ import annotations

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

    def extract(self, text: str) -> ExtractedIntent:
        normalized = text.casefold()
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
