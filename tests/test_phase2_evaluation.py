import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from itirf import (
    ConversionStatus,
    DecisionPolicy,
    IntentFrameworkBuilder,
    load_domain_pack,
    load_policy_pack,
    enforce_evaluation_gates,
    SemanticQualityGates,
)
from itirf.adapters import RecordedFixtureProvider
from itirf.evaluation import EvaluationCase, evaluate_framework


ROOT = Path(__file__).resolve().parents[1]


class Phase2EvaluationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.packs = tuple(
            load_domain_pack(directory)
            for directory in sorted(
                path for path in (ROOT / "domains").iterdir() if path.is_dir()
            )
        )
        self.fixture_payloads = {
            fixture.text: {
                "intent_mode": fixture.intent_mode.value,
                "business_action": fixture.business_action,
                "business_object": fixture.business_object,
                "confidence": 0.95,
            }
            for pack in self.packs
            for fixture in pack.fixtures
        }
        self.fixture_payloads["Submit an unknown request"] = {
            "intent_mode": "HIGH_LEVEL_JOURNEY",
            "business_action": "submit",
            "business_object": "request",
            "confidence": 0.95,
        }
        provider = RecordedFixtureProvider(self.fixture_payloads)
        builder = IntentFrameworkBuilder().with_provider(provider)
        for pack in self.packs:
            builder.add_domain_pack(pack)
        self.framework = builder.with_policy(
            load_policy_pack(ROOT / "policies" / "default" / "policy.json")
        ).build()

    def test_all_four_domain_fixtures_resolve_without_kernel_changes(self) -> None:
        for pack in self.packs:
            for fixture in pack.fixtures:
                with self.subTest(pack=pack.identifier, fixture=fixture.text):
                    result = self.framework.resolve(fixture.text)
                    self.assertEqual(result.domain, pack.identifier)
                    self.assertEqual(result.journey, fixture.expected_journey)
                    self.assertTrue(result.ready_for_rag_retrieval)

    def test_evaluation_reports_accuracy_gating_and_calibration(self) -> None:
        cases = tuple(
            EvaluationCase(
                fixture.text,
                pack.identifier,
                fixture.expected_journey,
                ConversionStatus.PASSED,
            )
            for pack in self.packs
            for fixture in pack.fixtures
        ) + (
            EvaluationCase(
                "Submit an unknown request",
                None,
                None,
                ConversionStatus.NEEDS_HUMAN_REVIEW,
            ),
        )

        report = evaluate_framework(self.framework, cases)

        expected_count = sum(len(pack.fixtures) for pack in self.packs) + 1
        self.assertEqual(report.case_count, expected_count)
        self.assertEqual(report.domain_accuracy, 1.0)
        self.assertEqual(report.journey_accuracy, 1.0)
        self.assertEqual(report.false_pass_rate, 0.0)
        self.assertEqual(report.false_review_rate, 0.0)
        self.assertLess(report.confidence_brier_score, 0.1)
        enforce_evaluation_gates(
            report,
            SemanticQualityGates(minimum_case_count=expected_count),
        )

    def test_release_gate_rejects_inaccurate_semantic_mapping(self) -> None:
        from itirf import EvaluationReport

        report = EvaluationReport(20, 1.0, 0.8, 0.0, 0.0, 0.05)

        with self.assertRaisesRegex(ValueError, "journey_accuracy"):
            enforce_evaluation_gates(report)

    def test_framework_is_concurrency_safe_and_scope_isolated(self) -> None:
        work = [
            (fixture.text, (pack.identifier,))
            for pack in self.packs
            for fixture in pack.fixtures
        ] * 5

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = tuple(
                executor.map(
                    lambda item: self.framework.resolve(
                        item[0], domain_scope=item[1]
                    ),
                    work,
                )
            )

        self.assertTrue(all(result.ready_for_rag_retrieval for result in results))
        self.assertTrue(
            all(len(result.metadata.domain_packs) == 1 for result in results)  # type: ignore[union-attr]
        )

    def test_multiple_frameworks_isolate_provider_pack_and_policy_concurrently(self) -> None:
        insurance = next(pack for pack in self.packs if pack.identifier == "insurance")
        travel = next(pack for pack in self.packs if pack.identifier == "travel")
        strict = (
            IntentFrameworkBuilder()
            .with_provider(RecordedFixtureProvider(self.fixture_payloads, name="strict-recorded"))
            .add_domain_pack(insurance)
            .with_policy(DecisionPolicy(identifier="strict", pass_threshold=0.99))
            .build()
        )
        travel_only = (
            IntentFrameworkBuilder()
            .with_provider(RecordedFixtureProvider(self.fixture_payloads, name="travel-recorded"))
            .add_domain_pack(travel)
            .build()
        )

        with ThreadPoolExecutor(max_workers=4) as executor:
            strict_results = tuple(
                executor.map(
                    strict.resolve,
                    ["Submit an insurance claim"] * 10,
                )
            )
            travel_results = tuple(
                executor.map(travel_only.resolve, ["Book a travel flight"] * 10)
            )

        self.assertTrue(
            all(result.conversion_status == ConversionStatus.PASSED_WITH_WARNING for result in strict_results)
        )
        self.assertTrue(all(result.domain == "travel" for result in travel_results))
        self.assertTrue(all(result.metadata.policy == "strict@1.0.0" for result in strict_results))  # type: ignore[union-attr]
        self.assertTrue(all(result.metadata.policy == "default@1.0.0" for result in travel_results))  # type: ignore[union-attr]


if __name__ == "__main__":
    unittest.main()