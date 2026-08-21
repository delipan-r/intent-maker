from __future__ import annotations

import json
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

from itirf.adapters.provider_json import extracted_intent_from_mapping
from itirf.contracts import ExtractedIntent, IntentMode
from itirf.ports import (
    MalformedProviderOutputError,
    ProviderCapabilities,
    ProviderConfigurationError,
)


class RecordedFixtureProvider:
    def __init__(
        self,
        fixtures: Mapping[str, Mapping[str, Any]],
        name: str = "recorded-fixture",
        version: str = "1.0.0",
    ) -> None:
        if not fixtures:
            raise ProviderConfigurationError("recorded provider requires fixtures")
        self._fixtures = MappingProxyType(dict(fixtures))
        self.capabilities = ProviderCapabilities(
            name=name,
            version=version,
            supported_modes=frozenset(IntentMode),
            confidence_semantics="recorded",
        )
        self.name = name
        self.version = version

    @classmethod
    def from_json(cls, path: str | Path) -> RecordedFixtureProvider:
        fixture_path = Path(path)
        try:
            data = json.loads(fixture_path.read_text(encoding="utf-8"))
            provider = data.get("provider", {})
            fixtures = {
                item["input"]: item["intent"] for item in data["fixtures"]
            }
            return cls(
                fixtures,
                name=provider.get("name", "recorded-fixture"),
                version=provider.get("version", "1.0.0"),
            )
        except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
            raise ProviderConfigurationError(
                f"invalid recorded provider fixture {fixture_path}: {error}"
            ) from error

    def extract(self, text: str) -> ExtractedIntent:
        try:
            payload = self._fixtures[text]
        except KeyError as error:
            raise MalformedProviderOutputError(
                f"no recorded extraction for input: {text}"
            ) from error
        return extracted_intent_from_mapping(payload, text)