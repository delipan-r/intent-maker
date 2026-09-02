import unittest

from itirf import (
    ConversionStatus,
    DecisionPolicy,
    DomainPack,
    ExtractedIntent,
    IntentFrameworkBuilder,
    JourneyDefinition,
    ResolutionContext,
    ResolutionRequest,
)
from itirf.contracts import IntentMode, IntentStep
from tests.support import TEST_INSURANCE_PACK


INSURANCE_DOMAIN_PACK = TEST_INSURANCE_PACK


class StaticProvider:
    def __init__(self, extracted: ExtractedIntent) -> None:
        self._extracted = extracted

    def extract(self, text: str) -> ExtractedIntent:
        return ExtractedIntent(
            source_text=text,
            intent_mode=self._extracted.intent_mode,
            business_action=self._extracted.business_action,
            business_object=self._extracted.business_object,
            expected_outcome=self._extracted.expected_outcome,
            confidence=self._extracted.confidence,
        )


class IntentFrameworkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.claim_provider = StaticProvider(
            ExtractedIntent(
                source_text="fixture",
                intent_mode=IntentMode.HIGH_LEVEL_JOURNEY,
                business_action="submit",
                business_object="claim",
                confidence=0.95,
            )
        )

    def test_builder_requires_provider_and_domain_pack(self) -> None:
        with self.assertRaisesRegex(ValueError, "provider"):
            IntentFrameworkBuilder().add_domain_pack(INSURANCE_DOMAIN_PACK).build()

        with self.assertRaisesRegex(ValueError, "domain pack"):
            IntentFrameworkBuilder().with_provider(self.claim_provider).build()

    def test_builder_rejects_duplicate_domain_pack(self) -> None:
        builder = IntentFrameworkBuilder().add_domain_pack(INSURANCE_DOMAIN_PACK)

        with self.assertRaisesRegex(ValueError, "duplicate domain pack"):
            builder.add_domain_pack(INSURANCE_DOMAIN_PACK)

    def test_framework_instances_keep_policies_isolated(self) -> None:
        default_framework = (
            IntentFrameworkBuilder()
            .with_provider(self.claim_provider)
            .add_domain_pack(INSURANCE_DOMAIN_PACK)
            .build()
        )
        strict_framework = (
            IntentFrameworkBuilder()
            .with_provider(self.claim_provider)
            .add_domain_pack(INSURANCE_DOMAIN_PACK)
            .with_policy(DecisionPolicy(pass_threshold=0.99))
            .build()
        )

        default_result = default_framework.resolve(
            "Verify insurance claim submission is successful"
        )
        strict_result = strict_framework.resolve(
            "Verify insurance claim submission is successful"
        )

        self.assertEqual(default_result.conversion_status, ConversionStatus.PASSED)
        self.assertEqual(
            strict_result.conversion_status, ConversionStatus.PASSED_WITH_WARNING
        )

    def test_resolve_request_preserves_context_and_scope_boundary(self) -> None:
        framework = (
            IntentFrameworkBuilder()
            .with_provider(self.claim_provider)
            .add_domain_pack(INSURANCE_DOMAIN_PACK)
            .build()
        )
        request = ResolutionRequest(
            source_text="Verify insurance claim submission is successful",
            domain_scope=("insurance",),
            context=ResolutionContext(
                request_id="request-1",
                correlation_id="correlation-1",
                caller_metadata=(("channel", "sdk"),),
            ),
        )

        result = framework.resolve_request(request)

        self.assertEqual(result.conversion_status, ConversionStatus.PASSED)
        self.assertEqual(result.domain, "insurance")

    def test_resolution_request_rejects_invalid_boundary_values(self) -> None:
        with self.assertRaisesRegex(ValueError, "language"):
            ResolutionRequest("text", language=" ")
        with self.assertRaisesRegex(ValueError, "at least one"):
            ResolutionRequest("text", domain_scope=())
        with self.assertRaisesRegex(ValueError, "duplicates"):
            ResolutionRequest("text", domain_scope=("insurance", "Insurance"))
        with self.assertRaisesRegex(ValueError, "duplicate caller metadata"):
            ResolutionContext(caller_metadata=(("Channel", "sdk"), ("channel", "cli")))

    def test_result_contains_versioned_decision_trace(self) -> None:
        framework = (
            IntentFrameworkBuilder()
            .with_provider(self.claim_provider)
            .add_domain_pack(INSURANCE_DOMAIN_PACK)
            .build()
        )

        result = framework.resolve("Verify insurance claim submission is successful")

        self.assertIsNotNone(result.metadata)
        assert result.metadata is not None
        self.assertEqual(result.metadata.framework_version, "0.9.0")
        self.assertEqual(result.metadata.contract_version, "1.6.0")
        self.assertEqual(result.metadata.domain_packs, ("insurance@1.1.0",))
        self.assertEqual(result.metadata.policy, "default@1.0.0")
        self.assertEqual(len(result.metadata.configuration_digest), 64)
        self.assertEqual(
            [record.stage for record in result.trace],
            [
                "input_validation",
                "spelling_normalization",
                "grammar_rewrite",
                "semantic_equivalence",
                "extraction",
                "normalization",
                "suggestion_generation",
                "domain_ranking",
                "journey_ranking",
                "ambiguity_evaluation",
                "confidence_evaluation",
                "policy_decision",
                "journey_expansion",
                "output_validation",
            ],
        )
        self.assertEqual(result.trace[-2].outcome, "EXPANDED")

    def test_second_domain_requires_no_kernel_change(self) -> None:
        travel_pack = DomainPack(
            identifier="travel",
            version="1.0.0",
            vocabulary={"travel": 8, "flight": 10},
            journeys=(
                JourneyDefinition(
                    identifier="flight_booking",
                    action="book",
                    business_object="flight",
                    steps=(IntentStep("navigate", "flight search"),),
                ),
            ),
        )
        travel_provider = StaticProvider(
            ExtractedIntent(
                source_text="fixture",
                intent_mode=IntentMode.HIGH_LEVEL_JOURNEY,
                business_action="book",
                business_object="flight",
                confidence=0.95,
            )
        )
        framework = (
            IntentFrameworkBuilder()
            .with_provider(travel_provider)
            .add_domain_pack(travel_pack)
            .build()
        )

        result = framework.resolve("Verify travel flight booking is successful")

        self.assertEqual(result.domain, "travel")
        self.assertEqual(result.journey, "flight_booking")
        self.assertEqual(result.conversion_status, ConversionStatus.PASSED)

    def test_close_domain_candidates_require_review(self) -> None:
        alternate_pack = DomainPack(
            identifier="alternate_insurance",
            version="1.0.0",
            vocabulary={"claim": 10, "policy": 10, "insurance": 8},
            journeys=(
                JourneyDefinition(
                    identifier="alternate_claim_submission",
                    action="submit",
                    business_object="claim",
                    steps=(IntentStep("submit", "alternate claim"),),
                ),
            ),
        )
        framework = (
            IntentFrameworkBuilder()
            .with_provider(self.claim_provider)
            .add_domain_pack(INSURANCE_DOMAIN_PACK)
            .add_domain_pack(alternate_pack)
            .build()
        )

        result = framework.resolve("Verify insurance claim submission")

        self.assertEqual(
            result.conversion_status, ConversionStatus.NEEDS_HUMAN_REVIEW
        )
        self.assertIn("MULTIPLE_DOMAIN_MATCH", result.ambiguities)

    def test_multiword_vocabulary_matches_across_punctuation(self) -> None:
        phrase_pack = DomainPack(
            identifier="phrase_insurance",
            version="1.0.0",
            vocabulary={"insurance claim": 10, "submission": 10},
            journeys=(
                JourneyDefinition(
                    identifier="phrase_claim_submission",
                    action="submit",
                    business_object="claim",
                    steps=(IntentStep("submit", "claim"),),
                ),
            ),
        )
        framework = (
            IntentFrameworkBuilder()
            .with_provider(self.claim_provider)
            .add_domain_pack(phrase_pack)
            .build()
        )

        result = framework.resolve("Verify insurance-claim submission")

        self.assertEqual(result.conversion_status, ConversionStatus.PASSED)
        self.assertIn("insurance claim", result.domain_candidates[0].evidence)

    def test_domain_pack_vocabulary_is_immutable(self) -> None:
        with self.assertRaises(TypeError):
            INSURANCE_DOMAIN_PACK.vocabulary["new-term"] = 1  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()