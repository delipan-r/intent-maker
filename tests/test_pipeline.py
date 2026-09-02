import unittest

from itirf.contracts import (
    AmbiguitySeverity,
    ConversionStatus,
    ExtractedIntent,
    IntentMode,
    RewriteCandidate,
)
from itirf.kernel.ranking import rank_domains
from itirf.pipeline import IntentPipeline
from itirf.providers import MockInsuranceProvider
from tests.support import TEST_INSURANCE_PACK


class StaticProvider:
    def __init__(self, extracted: ExtractedIntent) -> None:
        self.extracted = extracted

    def extract(self, text: str) -> ExtractedIntent:
        return ExtractedIntent(
            source_text=text,
            intent_mode=self.extracted.intent_mode,
            business_action=self.extracted.business_action,
            business_object=self.extracted.business_object,
            expected_outcome=self.extracted.expected_outcome,
            confidence=self.extracted.confidence,
            steps=self.extracted.steps,
            entities=self.extracted.entities,
            preconditions=self.extracted.preconditions,
            expected_results=self.extracted.expected_results,
            proposed_domain=self.extracted.proposed_domain,
            proposed_journey=self.extracted.proposed_journey,
            domain_confidence=self.extracted.domain_confidence,
            journey_confidence=self.extracted.journey_confidence,
        )


class CapturingProvider:
    def __init__(self) -> None:
        self.received_text = ""
        self._provider = MockInsuranceProvider()

    def extract(self, text: str) -> ExtractedIntent:
        self.received_text = text
        return self._provider.extract(text)


class RecordingProvider:
    def __init__(self) -> None:
        self.received_texts: list[str] = []
        self._provider = MockInsuranceProvider()

    def extract(self, text: str) -> ExtractedIntent:
        self.received_texts.append(text)
        return self._provider.extract(text)


class StaticGrammarRewriter:
    def __init__(self, rewritten: str) -> None:
        self.rewritten = rewritten

    def rewrite(self, value: str) -> RewriteCandidate:
        return RewriteCandidate(self.rewritten, 0.95, "test-grammar-model")


class FailingCandidateProvider(RecordingProvider):
    def extract(self, text: str) -> ExtractedIntent:
        if len(self.received_texts) == 1:
            raise RuntimeError("candidate failed")
        return super().extract(text)


class IntentPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pipeline = IntentPipeline(MockInsuranceProvider(), (TEST_INSURANCE_PACK,))

    def test_resolves_insurance_claim_submission(self) -> None:
        result = self.pipeline.run("Verify insurance claim submission is successful")

        self.assertEqual(result.conversion_status, ConversionStatus.PASSED)
        self.assertTrue(result.ready_for_rag_retrieval)
        self.assertFalse(result.human_review_required)
        self.assertEqual(result.domain, "insurance")
        self.assertEqual(result.journey, "claim_submission")
        self.assertEqual(len(result.steps), 4)

    def test_corrects_spelling_before_provider_and_preserves_original(self) -> None:
        provider = CapturingProvider()
        pipeline = IntentPipeline(provider, (TEST_INSURANCE_PACK,))

        result = pipeline.run("Verify cleiam is created")

        self.assertEqual(provider.received_text, "Verify claim is created")
        self.assertEqual(result.source_text, "Verify cleiam is created")
        trace = {record.stage: record for record in result.trace}
        self.assertEqual(trace["spelling_normalization"].outcome, "CORRECTED")
        self.assertIn(
            "cleiam->claim:distance=2",
            trace["spelling_normalization"].evidence,
        )

    def test_accepts_grammar_rewrite_when_canonical_extractions_agree(self) -> None:
        provider = RecordingProvider()
        pipeline = IntentPipeline(
            provider,
            (TEST_INSURANCE_PACK,),
            grammar_rewriter=StaticGrammarRewriter(
                "Submit a claim and verify that it is created."
            ),
        )

        result = pipeline.run("Submit claim and verify it is created")

        self.assertEqual(
            provider.received_texts,
            [
                "Submit claim and verify it is created",
                "Submit a claim and verify that it is created.",
            ],
        )
        self.assertEqual(result.source_text, "Submit claim and verify it is created")
        trace = {record.stage: record for record in result.trace}
        self.assertEqual(trace["semantic_equivalence"].outcome, "ACCEPTED")

    def test_rejects_rewrite_when_canonical_extractions_disagree(self) -> None:
        provider = RecordingProvider()
        pipeline = IntentPipeline(
            provider,
            (TEST_INSURANCE_PACK,),
            grammar_rewriter=StaticGrammarRewriter("Cancel the claim"),
        )

        result = pipeline.run("Submit the claim")

        self.assertEqual(provider.received_texts, ["Submit the claim", "Cancel the claim"])
        trace = {record.stage: record for record in result.trace}
        self.assertEqual(trace["semantic_equivalence"].outcome, "REJECTED")
        self.assertEqual(
            trace["semantic_equivalence"].references[0].value,
            "Submit the claim",
        )

    def test_rejects_negation_change_before_second_extraction(self) -> None:
        provider = RecordingProvider()
        pipeline = IntentPipeline(
            provider,
            (TEST_INSURANCE_PACK,),
            grammar_rewriter=StaticGrammarRewriter("Submit the claim"),
        )

        result = pipeline.run("Do not submit the claim")

        self.assertEqual(provider.received_texts, ["Do not submit the claim"])
        trace = {record.stage: record for record in result.trace}
        self.assertEqual(trace["semantic_equivalence"].outcome, "REJECTED")
        self.assertIn("negation_changed", trace["semantic_equivalence"].evidence)

    def test_candidate_extraction_failure_keeps_baseline_result(self) -> None:
        provider = FailingCandidateProvider()
        pipeline = IntentPipeline(
            provider,
            (TEST_INSURANCE_PACK,),
            grammar_rewriter=StaticGrammarRewriter(
                "Submit a claim and verify that it is created."
            ),
        )

        result = pipeline.run("Submit claim and verify it is created")

        self.assertNotEqual(result.conversion_status, ConversionStatus.PROVIDER_FAILURE)
        trace = {record.stage: record for record in result.trace}
        self.assertEqual(trace["semantic_equivalence"].outcome, "REJECTED")
        self.assertIn(
            "candidate_extraction_failed:RuntimeError",
            trace["semantic_equivalence"].evidence,
        )

    def test_private_ontology_canonicalizes_business_paraphrase(self) -> None:
        result = self.pipeline.run(
            "Ensure a policyholder can lodge a request for reimbursement "
            "after an insured loss"
        )

        self.assertEqual(result.domain, "insurance")
        self.assertEqual(result.journey, "claim_submission")
        self.assertEqual(result.conversion_status, ConversionStatus.PASSED_WITH_WARNING)
        self.assertEqual(len(result.steps), 4)
        normalization = next(
            record for record in result.trace if record.stage == "normalization"
        )
        self.assertEqual(normalization.rule_id, "normalization.private_ontology")

    def test_ai_semantic_proposal_is_deterministically_validated(self) -> None:
        pipeline = IntentPipeline(
            StaticProvider(
                ExtractedIntent(
                    "fixture",
                    IntentMode.DETAILED_PROCEDURAL,
                    "submit",
                    None,
                    confidence=0.94,
                    proposed_domain="insurance",
                    proposed_journey="claim_submission",
                    domain_confidence=0.93,
                    journey_confidence=0.92,
                )
            ),
            (TEST_INSURANCE_PACK,),
        )

        result = pipeline.run("Arrange compensation for the policyholder")

        self.assertEqual(result.domain, "insurance")
        self.assertEqual(result.journey, "claim_submission")
        self.assertIn("ai_semantic_mapping", result.journey_candidates[0].evidence)
        self.assertEqual(result.confidence.journey, 0.92)  # type: ignore[union-attr]

    def test_punctuation_does_not_change_domain_confidence(self) -> None:
        result = self.pipeline.run(
            "Verify insurance claim, submission is successful"
        )

        self.assertEqual(result.conversion_status, ConversionStatus.PASSED)
        assert result.confidence is not None
        self.assertEqual(result.confidence.domain, 0.9)

    def test_domain_confidence_uses_two_strongest_matches(self) -> None:
        extracted = ExtractedIntent(
            "insurance premium coverage",
            IntentMode.DETAILED_PROCEDURAL,
            None,
            None,
        )

        candidates = rank_domains(extracted, (TEST_INSURANCE_PACK,))

        self.assertEqual(candidates[0].confidence, 0.7)
        self.assertEqual(
            candidates[0].evidence,
            ("coverage", "insurance", "premium"),
        )

    def test_routes_missing_business_object_to_review(self) -> None:
        result = self.pipeline.run("Verify submission is successful")

        self.assertEqual(
            result.conversion_status, ConversionStatus.NEEDS_HUMAN_REVIEW
        )
        self.assertFalse(result.ready_for_rag_retrieval)
        self.assertIn("MISSING_BUSINESS_OBJECT", result.ambiguities)
        self.assertEqual(result.suggestions[0].field, "business_object")
        self.assertEqual(result.suggestions[0].value, "claim")
        self.assertEqual(result.steps, ())
        trace = {record.stage: record for record in result.trace}
        self.assertEqual(trace["policy_decision"].outcome, "NEEDS_HUMAN_REVIEW")
        self.assertEqual(trace["journey_expansion"].outcome, "SKIPPED")

    def test_canonicalizes_submit_for_filing_claim(self) -> None:
        result = self.pipeline.run("Verify filing an insurance claim is successful")

        self.assertEqual(result.conversion_status, ConversionStatus.PASSED_WITH_WARNING)
        self.assertEqual(result.journey, "claim_submission")
        self.assertEqual(result.suggestions, ())

    def test_canonicalizes_submit_for_claim_creation(self) -> None:
        result = self.pipeline.run("Verify insurance claim creation is successful")

        self.assertEqual(result.conversion_status, ConversionStatus.PASSED_WITH_WARNING)
        self.assertEqual(result.journey, "claim_submission")
        self.assertEqual(result.suggestions, ())

    def test_detailed_mode_preserves_supplied_steps(self) -> None:
        pipeline = IntentPipeline(
            StaticProvider(
                ExtractedIntent(
                    source_text="fixture",
                    intent_mode=IntentMode.DETAILED_PROCEDURAL,
                    business_action=None,
                    business_object=None,
                    confidence=0.95,
                    steps=("Open the claim", "Enter the claim details"),
                )
            ),
            (TEST_INSURANCE_PACK,),
        )

        result = pipeline.run("Process an insurance claim using supplied steps")

        self.assertEqual(result.conversion_status, ConversionStatus.PASSED)
        self.assertEqual(
            [step.target for step in result.steps],
            ["Open the claim", "Enter the claim details"],
        )
        self.assertEqual(
            next(record for record in result.trace if record.stage == "journey_expansion").outcome,
            "PRESERVED",
        )
        self.assertEqual(result.ambiguity_findings, ())

    def test_mixed_mode_preserves_steps_and_fills_template_gaps(self) -> None:
        pipeline = IntentPipeline(
            StaticProvider(
                ExtractedIntent(
                    source_text="fixture",
                    intent_mode=IntentMode.MIXED,
                    business_action="submit",
                    business_object="claim",
                    confidence=0.95,
                    steps=(
                        "Navigate to claim submission",
                        "Enter claimant reference",
                    ),
                )
            ),
            (TEST_INSURANCE_PACK,),
        )

        result = pipeline.run("Submit an insurance claim using these steps")

        self.assertEqual(result.conversion_status, ConversionStatus.PASSED)
        self.assertEqual(
            next(record for record in result.trace if record.stage == "journey_expansion").outcome,
            "MERGED",
        )
        self.assertEqual(len(result.steps), 5)
        self.assertEqual(
            sum(step.intent == "navigate" for step in result.steps),
            0,
        )

    def test_mixed_mode_without_steps_requires_review(self) -> None:
        pipeline = IntentPipeline(
            StaticProvider(
                ExtractedIntent(
                    source_text="fixture",
                    intent_mode=IntentMode.MIXED,
                    business_action="submit",
                    business_object="claim",
                    confidence=0.95,
                )
            ),
            (TEST_INSURANCE_PACK,),
        )

        result = pipeline.run("Submit an insurance claim")

        self.assertEqual(
            result.conversion_status, ConversionStatus.NEEDS_HUMAN_REVIEW
        )
        self.assertIn("MISSING_PROCEDURAL_STEPS", result.ambiguities)
        finding = result.ambiguity_findings[0]
        self.assertEqual(finding.severity, AmbiguitySeverity.HARD)

    def test_negated_action_is_a_hard_conflict(self) -> None:
        pipeline = IntentPipeline(
            StaticProvider(
                ExtractedIntent(
                    source_text="fixture",
                    intent_mode=IntentMode.HIGH_LEVEL_JOURNEY,
                    business_action="submit",
                    business_object="claim",
                    confidence=0.95,
                )
            ),
            (TEST_INSURANCE_PACK,),
        )

        result = pipeline.run("Never submit an insurance claim")

        self.assertEqual(
            result.conversion_status, ConversionStatus.NEEDS_HUMAN_REVIEW
        )
        self.assertIn("CONFLICTING_INTENT", result.ambiguities)

    def test_weak_domain_component_cannot_be_hidden_by_overall_score(self) -> None:
        pipeline = IntentPipeline(
            StaticProvider(
                ExtractedIntent(
                    source_text="fixture",
                    intent_mode=IntentMode.HIGH_LEVEL_JOURNEY,
                    business_action="submit",
                    business_object="claim",
                    confidence=0.95,
                )
            ),
            (TEST_INSURANCE_PACK,),
        )

        result = pipeline.run("Claim.")

        assert result.confidence is not None
        self.assertEqual(result.confidence.overall, 0.83)
        self.assertEqual(
            result.conversion_status, ConversionStatus.NEEDS_HUMAN_REVIEW
        )
        self.assertIn("DOMAIN_CONFIDENCE_BELOW_FLOOR", result.decision_reasons)


if __name__ == "__main__":
    unittest.main()