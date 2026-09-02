from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from typing import Any

from itirf.ports import (
    DuplicateProviderError,
    IntentProvider,
    ProviderCapabilities,
    ProviderConfigurationError,
    ProviderUnavailableError,
    UnknownProviderError,
)
from itirf.ports.extensions import ProviderFactory


@dataclass(frozen=True)
class _Registration:
    capabilities: ProviderCapabilities
    factory: ProviderFactory | None = None
    module: str | None = None
    attribute: str | None = None


class DefaultProviderRegistry:
    def __init__(self) -> None:
        self._registrations: dict[str, _Registration] = {}

    def register(
        self,
        name: str,
        factory: ProviderFactory,
        capabilities: ProviderCapabilities,
    ) -> DefaultProviderRegistry:
        self._add(name, _Registration(capabilities, factory=factory))
        return self

    def register_lazy(
        self,
        name: str,
        module: str,
        attribute: str,
        capabilities: ProviderCapabilities,
    ) -> DefaultProviderRegistry:
        if not module.strip() or not attribute.strip():
            raise ValueError("lazy provider module and attribute are required")
        self._add(
            name,
            _Registration(
                capabilities,
                module=module,
                attribute=attribute,
            ),
        )
        return self

    def create(self, name: str, **configuration: Any) -> IntentProvider:
        registration = self._get(name)
        missing = tuple(
            key
            for key in registration.capabilities.required_configuration
            if not configuration.get(key)
        )
        if missing:
            raise ProviderConfigurationError(
                f"provider {name!r} requires configuration: {', '.join(missing)}"
            )
        factory = registration.factory
        if factory is None:
            try:
                module = import_module(registration.module or "")
                factory = getattr(module, registration.attribute or "")
            except (ImportError, AttributeError) as error:
                raise ProviderUnavailableError(
                    f"provider {name!r} could not be loaded: {error}"
                ) from error
        provider = factory(**configuration)
        return provider

    def capabilities(self, name: str) -> ProviderCapabilities:
        return self._get(name).capabilities

    def available(self) -> tuple[str, ...]:
        return tuple(sorted(self._registrations))

    def _add(self, name: str, registration: _Registration) -> None:
        normalized = name.strip().casefold()
        if not normalized:
            raise ValueError("provider registration name is required")
        if normalized in self._registrations:
            raise DuplicateProviderError(f"duplicate provider: {name}")
        if registration.capabilities.name.casefold() != normalized:
            raise ValueError("registration name must match provider capabilities")
        self._registrations[normalized] = registration

    def _get(self, name: str) -> _Registration:
        try:
            return self._registrations[name.casefold()]
        except KeyError as error:
            raise UnknownProviderError(f"unknown provider: {name}") from error


def create_default_provider_registry() -> DefaultProviderRegistry:
    from itirf.contracts import IntentMode
    from itirf.providers import MockInsuranceProvider

    registry = DefaultProviderRegistry().register(
        "mock-insurance",
        lambda **configuration: MockInsuranceProvider(**configuration),
        MockInsuranceProvider.capabilities,
    )
    registry.register_lazy(
        "recorded-fixture",
        "itirf.adapters.recorded_provider",
        "RecordedFixtureProvider",
        ProviderCapabilities(
            "recorded-fixture",
            "1.0.0",
            frozenset(IntentMode),
            confidence_semantics="recorded",
            required_configuration=("fixtures",),
        ),
    )
    registry.register_lazy(
        "openai-json",
        "itirf.adapters.openai_provider",
        "OpenAIJsonProvider",
        ProviderCapabilities(
            "openai-json",
            "1.0.0",
            frozenset(IntentMode),
            confidence_semantics="model_reported_probability",
            required_configuration=("api_key",),
        ),
    )
    registry.register_lazy(
        "ollama-json",
        "itirf.adapters.ollama_provider",
        "OllamaJsonProvider",
        ProviderCapabilities(
            "ollama-json",
            "1.0.0",
            frozenset(IntentMode),
            confidence_semantics="model_reported_probability",
        ),
    )
    registry.register_lazy(
        "gliner2",
        "itirf.adapters.gliner2_provider",
        "GLiNER2Provider",
        ProviderCapabilities(
            "gliner2",
            "1.0.0",
            frozenset(IntentMode),
            confidence_semantics="model_reported_probability",
        ),
    )
    return registry