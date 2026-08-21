from dataclasses import dataclass

from itirf.contracts import ExtractedIntent, IntentMode
from itirf.ports import IntentProvider, MalformedProviderOutputError


@dataclass(frozen=True)
class ProviderConformanceCase:
    text: str
    expected_mode: IntentMode


def run_provider_conformance(
    provider: IntentProvider,
    cases: tuple[ProviderConformanceCase, ...],
) -> tuple[ExtractedIntent, ...]:
    capabilities = provider.capabilities
    if not capabilities.structured_output:
        raise MalformedProviderOutputError("provider must support structured output")
    results = []
    for case in cases:
        extracted = provider.extract(case.text)
        if not isinstance(extracted, ExtractedIntent):
            raise MalformedProviderOutputError("provider must return ExtractedIntent")
        if extracted.source_text != case.text:
            raise MalformedProviderOutputError("provider must preserve source text")
        if extracted.intent_mode != case.expected_mode:
            raise MalformedProviderOutputError("provider returned unexpected intent mode")
        if extracted.intent_mode not in capabilities.supported_modes:
            raise MalformedProviderOutputError("provider returned an unsupported mode")
        results.append(extracted)
    return tuple(results)