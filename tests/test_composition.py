import json
import tempfile
import unittest
from pathlib import Path

from itirf import (
    ComponentReference,
    ClientPrincipal,
    DomainPackRegistry,
    FrameworkManifest,
    PackCompileError,
    PolicyRegistry,
    ResolutionContext,
    ResolutionRequest,
    compile_runtime_bundle,
    load_domain_pack,
    load_framework_manifest,
    load_policy_pack,
    ontology_provider_configuration,
    override_runtime_provider,
)
from itirf.adapters import DefaultProviderRegistry, create_default_provider_registry
from itirf.cli import load_deployment_bundle
from itirf.ports import ProviderCapabilities
from tests.test_framework import StaticProvider
from itirf import ExtractedIntent, IntentMode


ROOT = Path(__file__).resolve().parents[1]


class FrameworkCompositionTests(unittest.TestCase):
    def test_ai_configuration_is_derived_from_private_ontology(self) -> None:
        pack = load_domain_pack(ROOT / "domains" / "insurance")

        configuration = ontology_provider_configuration((pack,))

        self.assertEqual(configuration["allowed_domains"], ("insurance",))
        self.assertEqual(
            configuration["allowed_journeys"],
            ("claim_cancellation", "claim_submission", "claim_update"),
        )
        self.assertEqual(configuration["allowed_objects"], ("claim",))
        self.assertIn("request for reimbursement", configuration["ontology_context"])
        self.assertIn("claim_submission", configuration["ontology_context"])
        self.assertEqual(configuration["ontology"][0]["domain"], "insurance")
        self.assertEqual(
            configuration["ontology"][0]["journeys"],
            ("claim_cancellation", "claim_submission", "claim_update"),
        )

    def test_component_reference_rejects_path_identifiers(self) -> None:
        with self.assertRaisesRegex(ValueError, "path-safe"):
            ComponentReference("../private", "1.0.0")

    def test_manifest_requires_client_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "manifest.json"
            path.write_text(
                json.dumps(
                    {
                        "identifier": "missing-client",
                        "version": "1.0.0",
                        "contract_version": "1.6.0",
                        "provider": {"name": "mock-insurance"},
                        "domain_packs": [
                            {"identifier": "insurance", "version": "1.1.0"}
                        ],
                        "policy": {"identifier": "default", "version": "1.1.0"},
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(PackCompileError, "client_identifier"):
                load_framework_manifest(path)

    def test_manifest_configuration_is_deeply_immutable(self) -> None:
        manifest = FrameworkManifest(
            identifier="test",
            client_identifier="client-a",
            version="1.0.0",
            contract_version="1.6.0",
            provider_name="recorded-fixture",
            provider_configuration={"fixtures": [{"text": "example"}]},
            domain_packs=(ComponentReference("insurance", "1.1.0"),),
            policy=ComponentReference("default", "1.1.0"),
            content_digest="digest",
        )

        with self.assertRaises(TypeError):
            manifest.provider_configuration["fixtures"][0]["text"] = "changed"

    def test_compiles_default_manifest_to_stable_runtime(self) -> None:
        manifest = load_framework_manifest(
            ROOT / "frameworks" / "default" / "manifest.json"
        )
        domain_registry = DomainPackRegistry()
        for directory in sorted((ROOT / "domains").iterdir()):
            domain_registry.register(load_domain_pack(directory))
        policy_registry = PolicyRegistry().register(
            load_policy_pack(ROOT / "policies" / "default" / "policy.json")
        )

        first = compile_runtime_bundle(
            manifest,
            create_default_provider_registry(),
            domain_registry,
            policy_registry,
        )
        second = compile_runtime_bundle(
            manifest,
            create_default_provider_registry(),
            domain_registry,
            policy_registry,
        )

        self.assertEqual(first.configuration_digest, second.configuration_digest)
        self.assertEqual(len(first.configuration_digest), 64)
        self.assertEqual(len(first.domain_packs), 4)
        result = first.build_framework().resolve(
            "Verify insurance claim submission is successful",
            domain_scope=("insurance",),
            principal=ClientPrincipal(
                "local-demo", "resolver", ("resolver",), "test-issuer"
            ),
        )
        self.assertEqual(result.domain, "insurance")
        self.assertEqual(result.metadata.configuration_digest, first.configuration_digest)
        self.assertEqual(result.metadata.client_identifier, "local-demo")

    def test_default_runtime_resolves_customer_creation_deterministically(self) -> None:
        bundle = load_deployment_bundle(ROOT)
        principal = ClientPrincipal(
            "local-demo", "resolver", ("resolver",), "test-issuer"
        )

        result = bundle.build_framework().resolve(
            "Please can you make sure that the custmer account gets created successfully?",
            principal=principal,
        )

        self.assertEqual(result.domain, "customer-management")
        self.assertEqual(result.journey, "customer_creation")
        self.assertIsNotNone(result.confidence)
        self.assertIsNone(result.provider_failure)

    def test_client_identity_changes_runtime_digest(self) -> None:
        manifest = load_framework_manifest(
            ROOT / "frameworks" / "default" / "manifest.json"
        )
        domain_registry = DomainPackRegistry()
        for directory in sorted((ROOT / "domains").iterdir()):
            domain_registry.register(load_domain_pack(directory))
        policy_registry = PolicyRegistry().register(
            load_policy_pack(ROOT / "policies" / "default" / "policy.json")
        )
        first = compile_runtime_bundle(
            manifest, create_default_provider_registry(), domain_registry, policy_registry
        )
        second = compile_runtime_bundle(
            __import__("dataclasses").replace(manifest, client_identifier="client-b"),
            create_default_provider_registry(),
            domain_registry,
            policy_registry,
        )

        self.assertNotEqual(first.configuration_digest, second.configuration_digest)

    def test_runtime_provider_override_has_distinct_configuration_identity(self) -> None:
        bundle = load_deployment_bundle(ROOT)
        provider = StaticProvider(
            ExtractedIntent(
                "fixture",
                IntentMode.HIGH_LEVEL_JOURNEY,
                "submit",
                "claim",
                confidence=0.9,
            )
        )
        capabilities = ProviderCapabilities(
            "alternate",
            "1.0.0",
            frozenset(IntentMode),
        )
        registry = DefaultProviderRegistry().register(
            "alternate", lambda **_configuration: provider, capabilities
        )

        first = override_runtime_provider(
            bundle, registry, "alternate", model_name="model-a"
        )
        second = override_runtime_provider(
            bundle, registry, "alternate", model_name="model-b"
        )

        self.assertIs(first.provider, provider)
        self.assertNotEqual(first.configuration_digest, bundle.configuration_digest)
        self.assertNotEqual(first.configuration_digest, second.configuration_digest)

    def test_bound_framework_rejects_missing_or_foreign_client_context(self) -> None:
        manifest = load_framework_manifest(
            ROOT / "frameworks" / "default" / "manifest.json"
        )
        domain_registry = DomainPackRegistry()
        for directory in sorted((ROOT / "domains").iterdir()):
            domain_registry.register(load_domain_pack(directory))
        policy_registry = PolicyRegistry().register(
            load_policy_pack(ROOT / "policies" / "default" / "policy.json")
        )
        framework = compile_runtime_bundle(
            manifest,
            create_default_provider_registry(),
            domain_registry,
            policy_registry,
        ).build_framework()
        text = "Verify insurance claim submission is successful"
        principal = ClientPrincipal(
            "local-demo", "resolver", ("resolver",), "test-issuer"
        )

        self.assertEqual(
            framework.resolve(text, principal=principal).metadata.client_identifier,
            "local-demo",
        )
        matching = framework.resolve_request(
            ResolutionRequest(
                text,
                context=ResolutionContext(client_identifier="local-demo"),
            ),
            principal,
        )
        self.assertEqual(matching.metadata.client_identifier, "local-demo")
        for client_identifier in ("", "client-b"):
            with self.subTest(client_identifier=client_identifier):
                with self.assertRaises(PermissionError):
                    framework.resolve_request(
                        ResolutionRequest(
                            text,
                            context=ResolutionContext(
                                client_identifier=client_identifier
                            ),
                        ),
                        principal,
                    )
        with self.assertRaises(PermissionError):
            framework.resolve(
                text,
                principal=ClientPrincipal(
                    "client-b", "resolver", ("resolver",), "test-issuer"
                ),
            )

    def test_manifest_rejects_duplicate_domain_selection(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "manifest.json"
            path.write_text(
                json.dumps(
                    {
                        "identifier": "invalid",
                        "client_identifier": "client-a",
                        "version": "1.0.0",
                        "contract_version": "1.6.0",
                        "provider": {"name": "mock-insurance"},
                        "domain_packs": [
                            {"identifier": "insurance", "version": "1.1.0"},
                            {"identifier": "Insurance", "version": "1.1.0"},
                        ],
                        "policy": {"identifier": "default", "version": "1.1.0"},
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(PackCompileError, "duplicate domain packs"):
                load_framework_manifest(path)

    def test_manifest_rejects_embedded_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "manifest.json"
            path.write_text(
                json.dumps(
                    {
                        "identifier": "invalid",
                        "client_identifier": "client-a",
                        "version": "1.0.0",
                        "contract_version": "1.6.0",
                        "provider": {
                            "name": "openai-json",
                            "configuration": {"api_key": "not-allowed"},
                        },
                        "domain_packs": [
                            {"identifier": "insurance", "version": "1.1.0"}
                        ],
                        "policy": {"identifier": "default", "version": "1.1.0"},
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(PackCompileError, "credentials"):
                load_framework_manifest(path)

    def test_runtime_rejects_unknown_exact_component_version(self) -> None:
        manifest = load_framework_manifest(
            ROOT / "frameworks" / "default" / "manifest.json"
        )
        domain_registry = DomainPackRegistry().register(
            load_domain_pack(ROOT / "domains" / "insurance")
        )
        policy_registry = PolicyRegistry().register(
            load_policy_pack(ROOT / "policies" / "default" / "policy.json")
        )

        with self.assertRaisesRegex(ValueError, "unknown domain pack"):
            compile_runtime_bundle(
                manifest,
                create_default_provider_registry(),
                domain_registry,
                policy_registry,
            )


if __name__ == "__main__":
    unittest.main()