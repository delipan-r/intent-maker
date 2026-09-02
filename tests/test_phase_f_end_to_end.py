import json
import tempfile
import unittest
from pathlib import Path

from itirf import (
    ConversionStatus,
    ClientPrincipal,
    DomainPackRegistry,
    PolicyRegistry,
    ReviewerCorrection,
    ReviewStatus,
    compile_runtime_bundle,
    deserialize_structured_intent,
    load_domain_pack,
    load_framework_manifest,
    load_policy_pack,
    serialize_structured_intent,
)
from itirf.adapters import create_default_provider_registry
from itirf.adapters.review_repository import JsonReviewRepository
from itirf.review import ReviewService


ROOT = Path(__file__).resolve().parents[1]


class PhaseFEndToEndTests(unittest.TestCase):
    def test_reviewed_intent_survives_restart_and_exports_final_artifacts(self) -> None:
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
        principal = ClientPrincipal(
            "local-demo",
            "reviewer",
            ("reviewer", "resolver", "replayer", "exporter"),
            "test-issuer",
        )
        original = bundle.build_framework().resolve(
            "Change insurance claim CLM-100", principal=principal
        )
        self.assertEqual(
            original.conversion_status, ConversionStatus.NEEDS_HUMAN_REVIEW
        )

        with tempfile.TemporaryDirectory() as temporary_directory:
            repository_path = Path(temporary_directory) / "reviews.json"
            service = ReviewService(
                JsonReviewRepository(repository_path, "local-demo"),
                "local-demo",
                principal,
                now=lambda: "2026-08-20T00:00:00Z",
                identifier_factory=lambda: "release-case",
            )
            case = service.create(original)
            service.approve(
                case.identifier,
                (
                    ReviewerCorrection("domain", original.domain, "insurance"),
                    ReviewerCorrection("journey", original.journey, "claim_update"),
                ),
                "Confirmed configured journey",
            )
            resolved = service.resolve_approved(case.identifier, bundle)
            restarted = JsonReviewRepository(repository_path, "local-demo").get(
                case.identifier
            )

        self.assertEqual(restarted.status, ReviewStatus.RESOLVED)
        self.assertEqual(restarted, resolved)
        self.assertIsNotNone(restarted.final_result)
        assert restarted.final_result is not None
        self.assertEqual(
            deserialize_structured_intent(
                serialize_structured_intent(restarted.final_result),
                "local-demo",
            ),
            restarted.final_result,
        )
        self.assertTrue(restarted.final_result.steps)
        self.assertIsNotNone(restarted.final_result.phase2_handoff)
        exported = json.loads(serialize_structured_intent(restarted.final_result))
        self.assertEqual(exported["artifact_type"], "structured_intent")
        self.assertTrue(
            exported["payload"]["phase2_handoff"]["eligible"],
            "the sole structured-intent output must retain downstream eligibility",
        )


if __name__ == "__main__":
    unittest.main()