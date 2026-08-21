import unittest

from itirf import IntentFrameworkBuilder
from itirf.adapters import DefaultProviderRegistry, create_default_provider_registry
from itirf.contracts import IntentMode
from itirf.ports import (
    DuplicateProviderError,
    ProviderCapabilities,
    ProviderCompatibilityError,
    ProviderConfigurationError,
    ProviderUnavailableError,
)
from itirf.providers import MockInsuranceProvider
from tests.support import TEST_INSURANCE_PACK


INSURANCE_DOMAIN_PACK = TEST_INSURANCE_PACK


class ProviderRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.capabilities = MockInsuranceProvider.capabilities

    def test_builder_creates_registered_provider(self) -> None:
        registry = DefaultProviderRegistry().register(
            "mock-insurance", lambda: MockInsuranceProvider(), self.capabilities
        )
        framework = (
            IntentFrameworkBuilder()
            .with_provider_registry(registry)
            .with_provider_name("mock-insurance")
            .add_domain_pack(INSURANCE_DOMAIN_PACK)
            .build()
        )

        result = framework.resolve("Submit an insurance claim successfully")

        self.assertEqual(result.domain, "insurance")
        self.assertEqual(registry.available(), ("mock-insurance",))

    def test_default_registry_exposes_lazy_and_builtin_providers(self) -> None:
        registry = create_default_provider_registry()

        self.assertEqual(
            registry.available(),
            (
                "gliner2",
                "mock-insurance",
                "ollama-json",
                "openai-json",
                "recorded-fixture",
            ),
        )

    def test_duplicate_provider_is_rejected(self) -> None:
        registry = DefaultProviderRegistry().register(
            "mock-insurance", lambda: MockInsuranceProvider(), self.capabilities
        )

        with self.assertRaises(DuplicateProviderError):
            registry.register(
                "mock-insurance", lambda: MockInsuranceProvider(), self.capabilities
            )

    def test_required_configuration_is_validated_before_factory(self) -> None:
        capabilities = ProviderCapabilities(
            "configured",
            "1.0.0",
            frozenset(IntentMode),
            required_configuration=("api_key",),
        )
        registry = DefaultProviderRegistry().register(
            "configured", lambda **_: MockInsuranceProvider(), capabilities
        )

        with self.assertRaises(ProviderConfigurationError):
            registry.create("configured")

    def test_lazy_import_failure_is_typed(self) -> None:
        capabilities = ProviderCapabilities(
            "missing", "1.0.0", frozenset(IntentMode)
        )
        registry = DefaultProviderRegistry().register_lazy(
            "missing", "itirf.missing_provider", "Provider", capabilities
        )

        with self.assertRaises(ProviderUnavailableError):
            registry.create("missing")

    def test_incompatible_provider_is_rejected_at_build(self) -> None:
        class IncompatibleProvider(MockInsuranceProvider):
            capabilities = ProviderCapabilities(
                "incompatible",
                "1.0.0",
                frozenset(IntentMode),
                minimum_contract_version="2.0.0",
                maximum_contract_version="2.9.9",
            )

        with self.assertRaises(ProviderCompatibilityError):
            (
                IntentFrameworkBuilder()
                .with_provider(IncompatibleProvider())
                .add_domain_pack(INSURANCE_DOMAIN_PACK)
                .build()
            )


if __name__ == "__main__":
    unittest.main()