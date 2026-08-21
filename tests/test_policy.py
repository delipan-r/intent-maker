import unittest

from itirf import ConversionStatus, DecisionPolicy


class DecisionPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = DecisionPolicy()

    def test_exact_review_threshold_is_warning(self) -> None:
        decision = self.policy.evaluate(0.80, (), 0.80, 0.80, 0.80)

        self.assertEqual(decision.status, ConversionStatus.PASSED_WITH_WARNING)
        self.assertEqual(decision.warnings, ("LOW_CONFIDENCE",))

    def test_exact_pass_threshold_passes(self) -> None:
        decision = self.policy.evaluate(0.90, (), 0.90, 0.90, 0.90)

        self.assertEqual(decision.status, ConversionStatus.PASSED)
        self.assertEqual(decision.reasons, ("ALL_CONFIDENCE_GATES_PASSED",))

    def test_below_review_threshold_requires_review(self) -> None:
        decision = self.policy.evaluate(0.79, (), 0.80, 0.80, 0.80)

        self.assertEqual(
            decision.status, ConversionStatus.NEEDS_HUMAN_REVIEW
        )
        self.assertIn(
            "OVERALL_CONFIDENCE_BELOW_REVIEW_THRESHOLD", decision.reasons
        )

    def test_invalid_component_floor_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "confidence floors"):
            DecisionPolicy(domain_floor=1.1)

    def test_confidence_inputs_must_be_in_unit_interval(self) -> None:
        policy = DecisionPolicy()

        with self.assertRaisesRegex(ValueError, r"in \[0,1\]"):
            policy.calculate_confidence(1.1, 0.9, 0.9)


if __name__ == "__main__":
    unittest.main()