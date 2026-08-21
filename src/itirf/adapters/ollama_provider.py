from __future__ import annotations

import json
from typing import Any, Mapping

from itirf.adapters.openai_provider import JsonTransport, UrllibJsonTransport
from itirf.adapters.provider_json import extracted_intent_from_mapping
from itirf.contracts import ExtractedIntent, IntentMode
from itirf.ports import MalformedProviderOutputError, ProviderCapabilities


class OllamaJsonProvider:
    name = "ollama-json"
    version = "1.0.0"
    capabilities = ProviderCapabilities(
        name=name,
        version=version,
        supported_modes=frozenset(IntentMode),
        supported_languages=frozenset({"en"}),
        confidence_semantics="model_reported_probability",
    )

    def __init__(
        self,
        model: str = "llama3.2",
        base_url: str = "http://localhost:11434",
        timeout: float = 30.0,
        transport: JsonTransport | None = None,
    ) -> None:
        self._model = model
        self._url = f"{base_url.rstrip('/')}/api/chat"
        self._timeout = timeout
        self._transport = transport or UrllibJsonTransport()

    def extract(self, text: str) -> ExtractedIntent:
        response = self._transport.post_json(
            self._url,
            {"Content-Type": "application/json"},
            {
                "model": self._model,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0},
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Extract test intent as JSON with intent_mode, business_action, "
                            "business_object, confidence, steps, entities, preconditions, "
                            "and expected_results. Do not generate automation steps."
                        ),
                    },
                    {"role": "user", "content": text},
                ],
            },
            self._timeout,
        )
        try:
            content = response["message"]["content"]
            payload = json.loads(content) if isinstance(content, str) else content
            if not isinstance(payload, dict):
                raise TypeError("content must be an object")
        except (KeyError, TypeError, json.JSONDecodeError) as error:
            raise MalformedProviderOutputError(
                f"invalid Ollama structured response: {error}"
            ) from error
        return extracted_intent_from_mapping(payload, text)