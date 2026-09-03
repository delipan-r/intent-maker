import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from itirf import (
    ClientPrincipal,
    ConversionStatus,
    ExtractedIntent,
    IntentMode,
    build_hybrid_runtime_bundle,
)
from itirf.cli import load_deployment_bundle
from tests.test_cli import ROOT
from tests.test_framework import StaticProvider


class CountingProvider:
    def __init__(self, delegate) -> None:
        self.delegate = delegate
        self.calls = 0

    def extract(self, text: str):
        self.calls += 1
        return self.delegate.extract(text)


class FailingProvider:
    def extract(self, text: str):
        raise RuntimeError("challenger unavailable")


class HybridResolverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bundle = load_deployment_bundle(ROOT)
        self.principal = ClientPrincipal(
            "local-demo", "resolver", ("resolver",), "test-issuer"
        )

    @staticmethod
    def provider(action: str | None, business_object: str | None, confidence: float):
        return StaticProvider(
            ExtractedIntent(
                "fixture",
                IntentMode.HIGH_LEVEL_JOURNEY,
                action,
                business_object,
                confidence=confidence,
            )
        )

    def hybrid(self, baseline_provider, challenger_provider):
        baseline = replace(
            self.bundle,
            provider=baseline_provider,
            configuration_digest="a" * 64,
        )
        challenger = replace(
            self.bundle,
            provider=challenger_provider,
            configuration_digest="b" * 64,
        )
        return build_hybrid_runtime_bundle(baseline, challenger)

    def test_strong_deterministic_journey_skips_challenger(self) -> None:
        challenger = CountingProvider(self.provider("unknown", "unknown", 0.99))
        hybrid = self.hybrid(self.bundle.provider, challenger)

        result = hybrid.build_framework().resolve(
            "Verify insurance claim submission is successful",
            principal=self.principal,
        )

        self.assertEqual(result.domain, "insurance")
        self.assertEqual(result.journey, "claim_submission")
        self.assertEqual(challenger.calls, 0)
        self.assertEqual(result.trace[-1].outcome, "PRIMARY_SKIPPED_FALLBACK")
        self.assertEqual(result.metadata.provider_name, "hybrid-fallback")
        self.assertEqual(
            result.metadata.configuration_digest, hybrid.configuration_digest
        )

    def test_challenger_can_rescue_missing_configured_journey(self) -> None:
        baseline = self.provider("unknown", "unknown", 0.95)
        challenger = CountingProvider(self.provider("submit", "claim", 0.90))
        hybrid = self.hybrid(baseline, challenger)

        result = hybrid.build_framework().resolve(
            "Verify insurance claim submission is successful",
            principal=self.principal,
        )

        self.assertEqual(challenger.calls, 1)
        self.assertEqual(result.journey, "claim_submission")
        self.assertEqual(result.trace[-1].outcome, "FALLBACK_SELECTED")

    def test_challenger_without_journey_cannot_replace_baseline(self) -> None:
        baseline = self.provider("unknown", "unknown", 0.60)
        challenger = self.provider("different", "object", 0.99)
        hybrid = self.hybrid(baseline, challenger)

        result = hybrid.build_framework().resolve(
            "Verify insurance claim submission is successful",
            principal=self.principal,
        )

        self.assertIsNone(result.journey)
        self.assertEqual(result.trace[-1].outcome, "PRIMARY_SELECTED")
        self.assertIn("no configured journey", result.trace[-1].evidence[0])

    def test_challenger_failure_falls_back_to_baseline(self) -> None:
        baseline = self.provider("unknown", "unknown", 0.60)
        hybrid = self.hybrid(baseline, FailingProvider())

        result = hybrid.build_framework().resolve(
            "Verify insurance claim submission is successful",
            principal=self.principal,
        )

        self.assertEqual(result.conversion_status, ConversionStatus.NEEDS_HUMAN_REVIEW)
        self.assertEqual(result.trace[-1].outcome, "PRIMARY_SELECTED")
        self.assertIn("provider failed", result.trace[-1].evidence[0])

    def test_hybrid_configuration_identity_includes_challenger(self) -> None:
        first = self.hybrid(
            self.bundle.provider, self.provider("submit", "claim", 0.90)
        )
        changed_challenger = replace(
            self.bundle,
            provider=self.provider("submit", "claim", 0.90),
            configuration_digest="c" * 64,
        )
        second = build_hybrid_runtime_bundle(
            replace(self.bundle, configuration_digest="a" * 64),
            changed_challenger,
        )

        self.assertNotEqual(first.configuration_digest, second.configuration_digest)

    def test_concurrent_challenger_rescue_is_consistent(self) -> None:
        hybrid = self.hybrid(
            self.provider("unknown", "unknown", 0.60),
            self.provider("submit", "claim", 0.90),
        ).build_framework()

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = tuple(
                executor.map(
                    lambda _: hybrid.resolve(
                        "Verify insurance claim submission is successful",
                        principal=self.principal,
                    ),
                    range(32),
                )
            )

        self.assertTrue(all(result.journey == "claim_submission" for result in results))
        self.assertTrue(all(result.trace[-1].outcome == "FALLBACK_SELECTED" for result in results))
        self.assertEqual(
            {result.metadata.configuration_digest for result in results},  # type: ignore[union-attr]
            {hybrid.configuration_digest},
        )

    def test_concurrent_challenger_failure_preserves_baseline(self) -> None:
        hybrid = self.hybrid(
            self.provider("unknown", "unknown", 0.60),
            FailingProvider(),
        ).build_framework()

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = tuple(
                executor.map(
                    lambda _: hybrid.resolve(
                        "Verify insurance claim submission is successful",
                        principal=self.principal,
                    ),
                    range(32),
                )
            )

        self.assertTrue(
            all(
                result.conversion_status == ConversionStatus.NEEDS_HUMAN_REVIEW
                for result in results
            )
        )
        self.assertTrue(all(result.trace[-1].outcome == "PRIMARY_SELECTED" for result in results))
        self.assertTrue(
            all("provider failed" in result.trace[-1].evidence[0] for result in results)
        )


if __name__ == "__main__":
    unittest.main()