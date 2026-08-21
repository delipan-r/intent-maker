import json
import unittest
from pathlib import Path

from itirf import ConversionStatus, IntentFrameworkBuilder, load_domain_pack, load_policy_pack
from itirf.adapters import RecordedFixtureProvider
from itirf.evaluation import EvaluationCase, evaluate_framework


ROOT = Path(__file__).resolve().parents[1]


class ExpandedEvaluationTests(unittest.TestCase):
    def test_cross_domain_corpus_meets_quality_gates(self) -> None:
        packs = tuple(
            load_domain_pack(path)
            for path in sorted((ROOT / "domains").iterdir())
            if path.is_dir()
        )
        dataset = json.loads(
            (ROOT / "tests" / "fixtures" / "evaluation_dataset.json").read_text(
                encoding="utf-8"
            )
        )
        payloads: dict[str, dict[str, object]] = {}
        cases: list[EvaluationCase] = []
        for pack in packs:
            for fixture in pack.fixtures:
                payload = {
                    "intent_mode": fixture.intent_mode.value,
                    "business_action": fixture.business_action,
                    "business_object": fixture.business_object,
                    "confidence": 0.95,
                }
                substitutions = {
                    "text": fixture.text,
                    "lower": fixture.text.lower(),
                    "upper": fixture.text.upper(),
                }
                for pattern in dataset["positive_variants"]:
                    text = pattern.format(**substitutions)
                    payloads[text] = payload
                    cases.append(
                        EvaluationCase(
                            text,
                            pack.identifier,
                            fixture.expected_journey,
                            ConversionStatus.PASSED,
                        )
                    )

        for text in dataset["negative_cases"]:
            payloads[text] = {
                "intent_mode": "HIGH_LEVEL_JOURNEY",
                "business_action": "process",
                "business_object": "unknown",
                "confidence": 0.95,
            }
            cases.append(
                EvaluationCase(
                    text,
                    None,
                    None,
                    ConversionStatus.NEEDS_HUMAN_REVIEW,
                )
            )

        builder = IntentFrameworkBuilder().with_provider(
            RecordedFixtureProvider(payloads, name="expanded-evaluation")
        )
        for pack in packs:
            builder.add_domain_pack(pack)
        framework = builder.with_policy(
            load_policy_pack(ROOT / "policies" / "default" / "policy.json")
        ).build()

        report = evaluate_framework(framework, tuple(cases))

        self.assertEqual(report.case_count, len(cases))
        self.assertGreaterEqual(report.domain_accuracy, 0.98)
        self.assertGreaterEqual(report.journey_accuracy, 0.98)
        self.assertLessEqual(report.false_pass_rate, 0.01)
        self.assertLessEqual(report.false_review_rate, 0.01)
        self.assertLess(report.confidence_brier_score, 0.1)


if __name__ == "__main__":
    unittest.main()