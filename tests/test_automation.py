from dataclasses import asdict
import json
import unittest

from itirf import (
    ConversionStatus,
    ExpectedResult,
    FrameworkMetadata,
    IntentEntity,
    IntentStep,
    Precondition,
    StructuredIntent,
    create_automation_brief,
    serialize_structured_intent,
)


class AutomationBriefTests(unittest.TestCase):
    def eligible_intent(self) -> StructuredIntent:
        return StructuredIntent(
            "Submit an insurance claim",
            ConversionStatus.PASSED,
            True,
            False,
            "insurance",
            "claim_submission",
            steps=(IntentStep("submit", "insurance claim"),),
            warnings=("CHECK_TEST_DATA",),
            metadata=FrameworkMetadata(
                "0.9.0",
                "1.6.0",
                "test-provider",
                "1.0.0",
                ("insurance@1.1.0",),
                "default@1.1.0",
                client_identifier="client-a",
                configuration_digest="a" * 64,
            ),
            entities=(IntentEntity("policy_number", "P-123", "string"),),
            preconditions=(Precondition("The policyholder is authenticated"),),
            expected_results=(ExpectedResult("A claim reference is displayed"),),
        )

    def test_brief_is_compact_and_bound_to_canonical_payload(self) -> None:
        intent = self.eligible_intent()
        brief = create_automation_brief(intent, "case-123-result")
        exported = json.loads(serialize_structured_intent(intent))

        self.assertTrue(intent.eligible_for_automation)
        self.assertEqual(
            brief.source_integrity_digest,
            exported["integrity_digest"],
        )
        self.assertEqual(brief.steps[0].action, "submit")
        self.assertEqual(brief.expected_results, ("A claim reference is displayed",))
        self.assertNotIn("trace", asdict(brief))
        self.assertNotIn("phase2_handoff", asdict(brief))

    def test_brief_can_redact_entity_values(self) -> None:
        brief = create_automation_brief(
            self.eligible_intent(),
            "case-123-result",
            redact_entity_values=True,
        )

        self.assertEqual(brief.entities[0].value, "[REDACTED]")

    def test_ineligible_intent_is_rejected(self) -> None:
        intent = StructuredIntent(
            "Submit something",
            ConversionStatus.NEEDS_HUMAN_REVIEW,
            False,
            True,
            None,
            None,
        )

        with self.assertRaisesRegex(ValueError, "not eligible"):
            create_automation_brief(intent, "case-123-result")


if __name__ == "__main__":
    unittest.main()