import unittest
from pathlib import Path

from itirf import (
    ClientPrincipal,
    DomainPackRegistry,
    PolicyRegistry,
    compile_runtime_bundle,
    load_domain_pack,
    load_framework_manifest,
    load_policy_pack,
    replay_extraction,
)
from itirf.adapters import create_default_provider_registry


ROOT = Path(__file__).resolve().parents[1]


class ReplayTests(unittest.TestCase):
    def test_replay_is_deterministic_from_stored_extraction(self) -> None:
        domains = DomainPackRegistry()
        for directory in sorted((ROOT / "domains").iterdir()):
            domains.register(load_domain_pack(directory))
        policies = PolicyRegistry().register(
            load_policy_pack(ROOT / "policies" / "default" / "policy.json")
        )
        bundle = compile_runtime_bundle(
            load_framework_manifest(ROOT / "frameworks" / "default" / "manifest.json"),
            create_default_provider_registry(),
            domains,
            policies,
        )
        text = "Verify insurance claim submission is successful"
        extracted = bundle.provider.extract(text)
        principal = ClientPrincipal(
            "local-demo", "operator", ("resolver", "replayer"), "test-issuer"
        )

        first = replay_extraction(bundle, extracted, principal, ("insurance",))
        second = replay_extraction(bundle, extracted, principal, ("insurance",))

        self.assertEqual(first, second)
        self.assertEqual(first.metadata.configuration_digest, bundle.configuration_digest)
        self.assertEqual(first.metadata.client_identifier, "local-demo")

    def test_replay_does_not_reprocess_stored_typo(self) -> None:
        domains = DomainPackRegistry()
        for directory in sorted((ROOT / "domains").iterdir()):
            domains.register(load_domain_pack(directory))
        policies = PolicyRegistry().register(
            load_policy_pack(ROOT / "policies" / "default" / "policy.json")
        )
        bundle = compile_runtime_bundle(
            load_framework_manifest(ROOT / "frameworks" / "default" / "manifest.json"),
            create_default_provider_registry(),
            domains,
            policies,
        )
        extracted = bundle.provider.extract("Verify cleiam is created")
        principal = ClientPrincipal(
            "local-demo", "operator", ("resolver", "replayer"), "test-issuer"
        )

        result = replay_extraction(bundle, extracted, principal, ("insurance",))

        self.assertEqual(result.source_text, "Verify cleiam is created")
        spelling = next(
            record for record in result.trace if record.stage == "spelling_normalization"
        )
        self.assertEqual(spelling.outcome, "UNCHANGED")


if __name__ == "__main__":
    unittest.main()