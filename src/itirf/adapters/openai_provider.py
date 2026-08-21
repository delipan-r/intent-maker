from __future__ import annotations

import json
from typing import Any, Mapping, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from itirf.adapters.provider_json import extracted_intent_from_mapping
from itirf.contracts import ExtractedIntent, IntentMode
from itirf.ports import (
    MalformedProviderOutputError,
    ProviderAuthenticationError,
    ProviderCapabilities,
    ProviderConfigurationError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)


class JsonTransport(Protocol):
    def post_json(
        self,
        url: str,
        headers: Mapping[str, str],
        payload: Mapping[str, Any],
        timeout: float,
    ) -> Mapping[str, Any]: ...


class UrllibJsonTransport:
    def post_json(
        self,
        url: str,
        headers: Mapping[str, str],
        payload: Mapping[str, Any],
        timeout: float,
    ) -> Mapping[str, Any]:
        request = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=dict(headers),
            method="POST",
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                value = json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if error.code in (401, 403):
                raise ProviderAuthenticationError(
                    f"provider authentication failed with HTTP {error.code}"
                ) from error
            if error.code == 429:
                retry_after_value = error.headers.get("Retry-After")
                try:
                    retry_after = (
                        float(retry_after_value)
                        if retry_after_value is not None
                        else None
                    )
                except ValueError:
                    retry_after = None
                raise ProviderRateLimitError(
                    "provider rate limit exceeded",
                    retry_after=retry_after,
                ) from error
            raise ProviderUnavailableError(
                f"provider request failed with HTTP {error.code}"
            ) from error
        except (URLError, TimeoutError, OSError) as error:
            raise ProviderUnavailableError(f"OpenAI request failed: {error}") from error
        except json.JSONDecodeError as error:
            raise MalformedProviderOutputError("OpenAI returned invalid JSON") from error
        if not isinstance(value, dict):
            raise MalformedProviderOutputError("OpenAI response must be a JSON object")
        return value


class OpenAIJsonProvider:
    name = "openai-json"
    version = "1.0.0"
    capabilities = ProviderCapabilities(
        name=name,
        version=version,
        supported_modes=frozenset(IntentMode),
        supported_languages=frozenset({"en"}),
        confidence_semantics="model_reported_probability",
        required_configuration=("api_key",),
    )

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4.1-mini",
        base_url: str = "https://api.openai.com/v1",
        timeout: float = 30.0,
        transport: JsonTransport | None = None,
    ) -> None:
        if not api_key.strip():
            raise ProviderConfigurationError("OpenAI api_key is required")
        self._api_key = api_key
        self._model = model
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._timeout = timeout
        self._transport = transport or UrllibJsonTransport()

    def extract(self, text: str) -> ExtractedIntent:
        response = self._transport.post_json(
            self._url,
            {
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            {
                "model": self._model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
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
            content = response["choices"][0]["message"]["content"]
            payload = json.loads(content) if isinstance(content, str) else content
            if not isinstance(payload, dict):
                raise TypeError("content must be an object")
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
            raise MalformedProviderOutputError(
                f"invalid OpenAI structured response: {error}"
            ) from error
        return extracted_intent_from_mapping(payload, text)