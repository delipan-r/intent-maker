import unittest
from dataclasses import asdict

from itirf import (
    ConversionStatus,
    DomainPack,
    ExpectedResult,
    ExtractedIntent,
    IntentEntity,
    IntentMode,
    IntentPipeline,
    IntentStep,
    JourneyDefinition,
    Precondition,
)


class StaticProvider:
    name = "phase1-static"
    version = "1.0.0"

    def __init__(self, extracted: ExtractedIntent) -> None:
        self.extracted = extracted

    def extract(self, text: str) -> ExtractedIntent:
        return self.extracted


class FailingProvider:
    def extract(self, text: str) -> ExtractedIntent:
        raise RuntimeError("provider unavailable")


def pack(*journeys: JourneyDefinition) -> DomainPack:
    return DomainPack(
        "insurance",
        "1.0.0",
        {"insurance": 10, "claim": 10},
        journeys,
    )


def extracted(**changes: object) -> ExtractedIntent:
    values: dict[str, object] = {
        "source_text": "Submit an insurance claim successfully",
        "intent_mode": IntentMode.HIGH_LEVEL_JOURNEY,
        "business_action": "submit",
        "business_object": "claim",
        "confidence": 0.95,
    }
    values.update(changes)
    return ExtractedIntent(**values)  # type: ignore[arg-type]


class Phase1AcceptanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.journey = JourneyDefinition(
            "claim_submission",
            "submit",
            "claim",
            (IntentStep("submit", "insurance claim"),),
        )

    def test_required_entities_block_until_supplied(self) -> None:
        required = JourneyDefinition(
            "claim_submission",
            "submit",
            "claim",
            (IntentStep("submit", "insurance claim"),),
            required_entities=("claim_id",),
        )
        missing = IntentPipeline(StaticProvider(extracted()), (pack(required),)).run("ignored")
        supplied = IntentPipeline(
            StaticProvider(extracted(entities=(IntentEntity("claim_id", "CLM-1"),))),
            (pack(required),),
        ).run("ignored")

        self.assertIn("MISSING_REQUIRED_ENTITY", missing.ambiguities)
        self.assertEqual(missing.conversion_status, ConversionStatus.NEEDS_HUMAN_REVIEW)
        self.assertEqual(supplied.conversion_status, ConversionStatus.PASSED)

    def test_multiple_journeys_route_to_review(self) -> None:
        alternate = JourneyDefinition(
            "alternate_submission",
            "submit",
            "claim",
            (IntentStep("submit", "alternate claim"),),
        )
        result = IntentPipeline(
            StaticProvider(extracted()), (pack(self.journey, alternate),)
        ).run("ignored")

        self.assertIn("MULTIPLE_JOURNEY_MATCH", result.ambiguities)
        self.assertFalse(result.ready_for_rag_retrieval)

    def test_mixed_procedural_conflict_routes_to_review(self) -> None:
        result = IntentPipeline(
            StaticProvider(
                extracted(
                    intent_mode=IntentMode.MIXED,
                    steps=("Do not submit the insurance claim",),
                )
            ),
            (pack(self.journey),),
        ).run("ignored")

        self.assertIn("PROCEDURAL_TEMPLATE_CONFLICT", result.ambiguities)
        self.assertEqual(result.conversion_status, ConversionStatus.NEEDS_HUMAN_REVIEW)

    def test_insufficient_detail_is_warning_and_remains_eligible(self) -> None:
        result = IntentPipeline(
            StaticProvider(extracted(source_text="Insurance claim")),
            (pack(self.journey),),
        ).run("ignored")

        self.assertEqual(result.conversion_status, ConversionStatus.PASSED_WITH_WARNING)
        self.assertIn("INSUFFICIENT_DETAIL", result.warnings)
        self.assertTrue(result.ready_for_rag_retrieval)

    def test_provider_failure_is_typed_and_blocked(self) -> None:
        result = IntentPipeline(FailingProvider(), (pack(self.journey),)).run("valid input")

        self.assertEqual(result.conversion_status, ConversionStatus.PROVIDER_FAILURE)
        self.assertIsNotNone(result.provider_failure)
        self.assertFalse(result.ready_for_rag_retrieval)
        self.assertFalse(result.phase2_handoff.eligible)  # type: ignore[union-attr]

    def test_document_fields_flow_to_versioned_handoff(self) -> None:
        entity = IntentEntity("claim_id", "CLM-1", confidence=0.9)
        precondition = Precondition("Policy is active")
        expected = ExpectedResult("Claim is accepted")
        result = IntentPipeline(
            StaticProvider(
                extracted(
                    entities=(entity,),
                    preconditions=(precondition,),
                    expected_results=(expected,),
                )
            ),
            (pack(self.journey),),
        ).run("ignored")

        self.assertEqual(result.entities, (entity,))
        self.assertEqual(result.phase2_handoff.expected_results, (expected,))  # type: ignore[union-attr]
        self.assertEqual(result.phase2_handoff.contract_version, "1.6.0")  # type: ignore[union-attr]

    def test_result_and_trace_are_golden_deterministic(self) -> None:
        pipeline = IntentPipeline(StaticProvider(extracted()), (pack(self.journey),))

        first = pipeline.run("ignored")
        second = pipeline.run("ignored")

        self.assertEqual(asdict(first), asdict(second))
        self.assertEqual(
            [record.sequence for record in first.trace],
            list(range(1, len(first.trace) + 1)),
        )
        self.assertTrue(all(record.rule_id for record in first.trace))
        self.assertTrue(first.domain_candidates[0].evidence_refs)
        self.assertTrue(first.steps[0].evidence)
        suggestion_result = IntentPipeline(
            StaticProvider(extracted(business_action=None)), (pack(self.journey),)
        ).run("ignored")
        self.assertTrue(suggestion_result.suggestions[0].evidence_refs)
        suggestion_trace = next(
            record
            for record in suggestion_result.trace
            if record.stage == "suggestion_generation"
        )
        self.assertTrue(suggestion_trace.references)

    def test_empty_input_is_rejected_before_provider(self) -> None:
        with self.assertRaisesRegex(ValueError, "must not be empty"):
            IntentPipeline(StaticProvider(extracted()), (pack(self.journey),)).run(" ")


if __name__ == "__main__":
    unittest.main()