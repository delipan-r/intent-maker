import unittest
import tempfile
from pathlib import Path

from itirf import (
    ConversionStatus,
    ClientPrincipal,
    ExtractedIntent,
    FeedbackAdjustment,
    InMemoryFeedbackStore,
    JsonFeedbackStore,
    IntentFrameworkBuilder,
    IntentMode,
    ReviewerCorrection,
)
from tests.test_framework import StaticProvider
from itirf.adapters.review_repository import InMemoryReviewRepository
from itirf.review import ReviewService
from itirf import StructuredIntent
from tests.support import TEST_INSURANCE_PACK


INSURANCE_DOMAIN_PACK = TEST_INSURANCE_PACK


class FeedbackTests(unittest.TestCase):
    def test_feedback_is_bounded_and_traced(self) -> None:
        store = InMemoryFeedbackStore("local-demo")
        store.record_feedback(
            FeedbackAdjustment(
                "feedback-1", "local-demo", "domain", "insurance", 0.8, "case-1", "reviewer"
            )
        )
        provider = StaticProvider(
            ExtractedIntent(
                "fixture", IntentMode.HIGH_LEVEL_JOURNEY, "submit", "claim", confidence=0.95
            )
        )
        framework = (
            IntentFrameworkBuilder()
            .with_provider(provider)
            .add_domain_pack(INSURANCE_DOMAIN_PACK)
            .with_feedback_source(store)
            .build()
        )

        result = framework.resolve("Verify insurance claim submission")

        confidence_trace = next(
            record for record in result.trace if record.stage == "confidence_evaluation"
        )
        self.assertTrue(
            any("feedback=feedback-1" in item for item in confidence_trace.evidence)
        )
        self.assertLessEqual(result.domain_candidates[0].confidence, 1.0)

    def test_feedback_ids_are_deduplicated(self) -> None:
        store = InMemoryFeedbackStore("local-demo")
        adjustment = FeedbackAdjustment(
            "feedback-1", "local-demo", "journey", "claim_submission", 0.05, "case-1", "reviewer"
        )
        store.record_feedback(adjustment)
        store.record_feedback(adjustment)
        intent = ExtractedIntent("text", IntentMode.HIGH_LEVEL_JOURNEY, "submit", "claim")
        self.assertEqual(store.adjustments(intent), (adjustment,))

    def test_json_feedback_survives_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "feedback.json"
            adjustment = FeedbackAdjustment(
                "feedback-1", "local-demo", "domain", "insurance", 0.05, "case-1", "reviewer"
            )
            JsonFeedbackStore(path, "local-demo").record_feedback(adjustment)
            intent = ExtractedIntent("text", IntentMode.HIGH_LEVEL_JOURNEY, None, None)
            self.assertEqual(
                JsonFeedbackStore(path, "local-demo").adjustments(intent),
                (adjustment,),
            )

    def test_feedback_publication_requires_approved_matching_case(self) -> None:
        repository = InMemoryReviewRepository("local-demo")
        service = ReviewService(
            repository,
            "local-demo",
            ClientPrincipal(
                "local-demo", "reviewer", ("reviewer",), "test-issuer"
            ),
            now=lambda: "now",
            identifier_factory=lambda: "case-1",
        )
        case = service.create(
            StructuredIntent(
                "text", ConversionStatus.NEEDS_HUMAN_REVIEW, False, True, None, None
            )
        )
        store = InMemoryFeedbackStore("local-demo")
        adjustment = FeedbackAdjustment(
            "feedback-1", "local-demo", "domain", "insurance", 0.05, case.identifier, "reviewer"
        )
        with self.assertRaisesRegex(ValueError, "approved"):
            service.publish_feedback(case.identifier, (adjustment,), store)
        service.approve(case.identifier)
        service.publish_feedback(case.identifier, (adjustment,), store)
        self.assertEqual(len(store.adjustments(self.claim_intent())), 1)

    def test_feedback_store_rejects_foreign_client_adjustment(self) -> None:
        store = InMemoryFeedbackStore("client-a")
        adjustment = FeedbackAdjustment(
            "feedback-foreign",
            "client-b",
            "domain",
            "insurance",
            0.05,
            "case-1",
            "reviewer",
        )
        with self.assertRaises(PermissionError):
            store.record_feedback(adjustment)

    def test_approved_semantic_feedback_teaches_private_alias(self) -> None:
        repository = InMemoryReviewRepository("local-demo")
        service = ReviewService(
            repository,
            "local-demo",
            ClientPrincipal("local-demo", "reviewer", ("reviewer",), "test-issuer"),
            now=lambda: "now",
            identifier_factory=lambda: "case-semantic",
        )
        case = service.create(
            StructuredIntent(
                "Escalate an insurance claim",
                ConversionStatus.NEEDS_HUMAN_REVIEW,
                False,
                True,
                "insurance",
                None,
            )
        )
        service.approve(
            case.identifier,
            (
                ReviewerCorrection("business_action", None, "submit"),
            ),
        )
        store = InMemoryFeedbackStore("local-demo")
        service.publish_feedback(
            case.identifier,
            (
                FeedbackAdjustment(
                    "feedback-semantic",
                    "local-demo",
                    "action_alias",
                    "submit",
                    0.9,
                    case.identifier,
                    "approved-review",
                    "Escalate",
                ),
            ),
            store,
        )
        provider = StaticProvider(
            ExtractedIntent(
                "fixture",
                IntentMode.HIGH_LEVEL_JOURNEY,
                None,
                "claim",
                confidence=0.95,
            )
        )
        framework = (
            IntentFrameworkBuilder()
            .with_provider(provider)
            .add_domain_pack(INSURANCE_DOMAIN_PACK)
            .with_feedback_source(store)
            .build()
        )

        result = framework.resolve("Escalate an insurance claim")

        self.assertEqual(result.domain, "insurance")
        self.assertEqual(result.journey, "claim_submission")

    def test_semantic_feedback_target_must_match_approved_correction(self) -> None:
        repository = InMemoryReviewRepository("local-demo")
        service = ReviewService(
            repository,
            "local-demo",
            ClientPrincipal("local-demo", "reviewer", ("reviewer",), "test-issuer"),
            now=lambda: "now",
            identifier_factory=lambda: "case-semantic-invalid",
        )
        case = service.create(
            StructuredIntent(
                "Escalate an insurance claim",
                ConversionStatus.NEEDS_HUMAN_REVIEW,
                False,
                True,
                "insurance",
                None,
            )
        )
        service.approve(
            case.identifier,
            (
                ReviewerCorrection("business_action", None, "submit"),
            ),
        )

        with self.assertRaisesRegex(ValueError, "approved business_action"):
            service.publish_feedback(
                case.identifier,
                (
                    FeedbackAdjustment(
                        "feedback-invalid",
                        "local-demo",
                        "action_alias",
                        "cancel",
                        0.9,
                        case.identifier,
                        "approved-review",
                        "Escalate",
                    ),
                ),
                InMemoryFeedbackStore("local-demo"),
            )

    @staticmethod
    def claim_intent() -> ExtractedIntent:
        return ExtractedIntent("text", IntentMode.HIGH_LEVEL_JOURNEY, "submit", "claim")


if __name__ == "__main__":
    unittest.main()