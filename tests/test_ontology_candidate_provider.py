import hashlib
import unittest

from itirf.adapters import (
    GLiNER2OntologyCandidateProvider,
    StructuredOntologyCandidateProvider,
    ontology_proposals_from_mapping,
)
from itirf.contracts import ExtractedIntent, IntentMode, SourceSection
from itirf.ports import MalformedProviderOutputError


class StaticExtractor:
    def __init__(self, payload: object) -> None:
        self.payload = payload

    def extract(self, sections: object, schema: object) -> object:
        return self.payload


class OntologyCandidateProviderTests(unittest.TestCase):
    def test_recorded_ai_mapping_uses_the_same_evidence_validation(self) -> None:
        payload = {
            "candidates": [
                {
                    "identifier": "candidate-action",
                    "kind": "ACTION",
                    "canonical_value": "submit",
                    "grounding": "EVIDENCE_LINKED",
                    "evidence": [
                        {"section_identifier": "section-1", "quote": "Submit a claim"}
                    ],
                }
            ],
            "templates": [],
        }
        result = ontology_proposals_from_mapping(payload, (self.section(),))
        self.assertEqual(result.candidates[0].canonical_value, "submit")
        payload["candidates"][0]["evidence"][0]["quote"] = "invented evidence"
        with self.assertRaisesRegex(MalformedProviderOutputError, "quote is not present"):
            ontology_proposals_from_mapping(payload, (self.section(),))

    def test_builds_evidence_bound_candidates_and_template_drafts(self) -> None:
        provider = StructuredOntologyCandidateProvider(
            StaticExtractor(
                {
                    "candidates": [
                        {
                            "identifier": "journey-1",
                            "kind": "JOURNEY",
                            "canonical_value": "claim_submission",
                            "grounding": "EVIDENCE_LINKED",
                            "evidence": [
                                {"section_identifier": "section-1", "quote": "Submit a claim"}
                            ],
                            "model_confidence": 0.91,
                        }
                    ],
                    "templates": [
                        {
                            "identifier": "template-1",
                            "journey_identifier": "claim_submission",
                            "grounding": "AI_INFERRED_REQUIRES_SME_AUTHORSHIP",
                            "steps": [{"intent": "submit", "target": "claim"}],
                        }
                    ],
                }
            )
        )

        result = provider.propose((self.section(),))

        self.assertEqual(result.candidates[0].canonical_value, "claim_submission")
        self.assertEqual(result.candidates[0].evidence[0].section_digest, self.section().content_digest)
        self.assertEqual(result.templates[0].steps[0].source, "ai-draft")

    def test_rejects_hallucinated_evidence_and_unknown_fields(self) -> None:
        provider = StructuredOntologyCandidateProvider(
            StaticExtractor(
                {
                    "candidates": [
                        {
                            "identifier": "journey-1",
                            "kind": "JOURNEY",
                            "canonical_value": "claim_submission",
                            "grounding": "EVIDENCE_LINKED",
                            "evidence": [
                                {"section_identifier": "section-1", "quote": "Invented wording"}
                            ],
                        }
                    ]
                }
            )
        )
        with self.assertRaisesRegex(MalformedProviderOutputError, "not present"):
            provider.propose((self.section(),))

        unknown = StructuredOntologyCandidateProvider(StaticExtractor({"unexpected": True}))
        with self.assertRaisesRegex(MalformedProviderOutputError, "unknown ontology output"):
            unknown.propose((self.section(),))

    def test_gliner2_adapter_deduplicates_constrained_runtime_mappings(self) -> None:
        class IntentProvider:
            def extract(self, text: str) -> ExtractedIntent:
                return ExtractedIntent(
                    text,
                    IntentMode.HIGH_LEVEL_JOURNEY,
                    "submit",
                    "claim",
                    confidence=0.9,
                    proposed_domain="insurance",
                    proposed_journey="claim_submission",
                    domain_confidence=0.91,
                    journey_confidence=0.89,
                )

        result = GLiNER2OntologyCandidateProvider(IntentProvider()).propose(
            (self.section(), self.section("section-2"))
        )
        self.assertEqual(len(result.candidates), 4)
        self.assertTrue(all(len(item.evidence) == 2 for item in result.candidates))

    @staticmethod
    def section(identifier: str = "section-1") -> SourceSection:
        text = "A policyholder can Submit a claim"
        return SourceSection(
            identifier,
            "source-1",
            "paragraph:1",
            text,
            hashlib.sha256(text.encode()).hexdigest(),
        )


if __name__ == "__main__":
    unittest.main()