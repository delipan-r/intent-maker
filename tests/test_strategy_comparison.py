import unittest

from itirf import (
    ConversionStatus,
    EvaluationCase,
    ExtractedIntent,
    IntentFrameworkBuilder,
    IntentMode,
    compare_resolution_strategies,
    enforce_strategy_gates,
    SemanticQualityGates,
)
from itirf.hybrid import HybridIntentFramework
from tests.support import TEST_INSURANCE_PACK
from tests.test_framework import StaticProvider


class StrategyComparisonTests(unittest.TestCase):
    @staticmethod
    def framework(action: str, business_object: str, confidence: float):
        provider = StaticProvider(
            ExtractedIntent(
                "fixture",
                IntentMode.HIGH_LEVEL_JOURNEY,
                action,
                business_object,
                confidence=confidence,
            )
        )
        return (
            IntentFrameworkBuilder()
            .with_provider(provider)
            .add_domain_pack(TEST_INSURANCE_PACK)
            .build()
        )

    def test_comparison_reports_journey_and_review_improvement(self) -> None:
        baseline = self.framework("unknown", "unknown", 0.6)
        candidate = self.framework("submit", "claim", 0.95)
        hybrid = HybridIntentFramework(baseline, candidate, "a" * 64)
        cases = (
            EvaluationCase(
                "Verify insurance claim submission is successful",
                "insurance",
                "claim_submission",
                ConversionStatus.PASSED,
            ),
        )

        report = compare_resolution_strategies(baseline, hybrid, cases)

        self.assertEqual(report.journey_improvements, 1)
        self.assertEqual(report.journey_regressions, 0)
        self.assertEqual(report.baseline.missing_journey_rate, 1.0)
        self.assertEqual(report.challenger.missing_journey_rate, 0.0)
        self.assertEqual(report.review_reduction_rate, 1.0)
        enforce_strategy_gates(
            report,
            SemanticQualityGates(
                minimum_case_count=1,
                maximum_false_review_rate=1.0,
                maximum_confidence_brier_score=1.0,
            ),
        )


if __name__ == "__main__":
    unittest.main()