import unittest

from itirf import (
    ConversionStatus,
    DecisionPolicy,
    DomainPackRegistry,
    OntologyCandidate,
    OntologyCandidateKind,
    PackDraft,
    PackDraftStatus,
    ProposalGrounding,
    SourceEvidence,
    transition_pack_draft,
)
from itirf.adapters import GLiNER2Provider
from itirf.kernel.expansion import expand_journey
from itirf.ports import MalformedProviderOutputError
from tests.support import TEST_INSURANCE_PACK


_DIGEST = "a" * 64


class StaticExtractor:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload

    def extract(self, text: str, schema: object) -> dict[str, object]:
        return self.payload


class PrivateOntologyCheckpointTests(unittest.TestCase):
    def test_evidence_linked_candidate_requires_evidence(self) -> None:
        with self.assertRaisesRegex(ValueError, "requires source evidence"):
            OntologyCandidate(
                "candidate-1",
                OntologyCandidateKind.JOURNEY,
                "claim_submission",
                ProposalGrounding.EVIDENCE_LINKED,
            )

    def test_inferred_candidate_is_explicitly_untrusted(self) -> None:
        candidate = OntologyCandidate(
            "candidate-1",
            OntologyCandidateKind.JOURNEY,
            "claim_submission",
            ProposalGrounding.AI_INFERRED_REQUIRES_SME_AUTHORSHIP,
            model_confidence=0.99,
        )

        self.assertEqual(
            candidate.grounding,
            ProposalGrounding.AI_INFERRED_REQUIRES_SME_AUTHORSHIP,
        )
        self.assertEqual(candidate.model_confidence, 0.99)

    def test_draft_cannot_enter_published_pack_registry(self) -> None:
        draft = self.draft()

        with self.assertRaisesRegex(TypeError, "validated DomainPack"):
            DomainPackRegistry().register(draft)  # type: ignore[arg-type]

    def test_lifecycle_requires_two_approvals_before_validation(self) -> None:
        draft = self.draft(PackDraftStatus.IN_REVIEW)

        with self.assertRaisesRegex(ValueError, "IN_REVIEW -> VALIDATED"):
            transition_pack_draft(draft, PackDraftStatus.VALIDATED)

        first = transition_pack_draft(draft, PackDraftStatus.FIRST_APPROVED)
        second = transition_pack_draft(first, PackDraftStatus.SECOND_APPROVED)
        validated = transition_pack_draft(second, PackDraftStatus.VALIDATED)
        self.assertEqual(validated.status, PackDraftStatus.VALIDATED)

    def test_revision_changes_invalidate_approvals(self) -> None:
        first = transition_pack_draft(
            self.draft(PackDraftStatus.IN_REVIEW), PackDraftStatus.FIRST_APPROVED
        )
        changes = transition_pack_draft(first, PackDraftStatus.CHANGES_REQUIRED)
        revised = transition_pack_draft(
            changes, PackDraftStatus.IN_REVIEW, content_digest="b" * 64
        )

        self.assertEqual(revised.status, PackDraftStatus.IN_REVIEW)
        self.assertEqual(revised.revision, 2)
        self.assertEqual(revised.content_digest, "b" * 64)

    def test_changes_required_cannot_reuse_approved_revision(self) -> None:
        changes = self.draft(PackDraftStatus.CHANGES_REQUIRED)

        with self.assertRaisesRegex(ValueError, "new content digest"):
            transition_pack_draft(changes, PackDraftStatus.IN_REVIEW)
        with self.assertRaisesRegex(ValueError, "new content digest"):
            transition_pack_draft(
                changes, PackDraftStatus.IN_REVIEW, content_digest=_DIGEST
            )

    def test_runtime_ai_rejects_value_outside_private_ontology(self) -> None:
        provider = GLiNER2Provider(
            extractor=StaticExtractor(
                {
                    "intent_mode": "HIGH_LEVEL_JOURNEY",
                    "proposed_domain": "banking",
                    "proposed_journey": "transfer_funds",
                    "business_action": "transfer",
                    "business_object": "funds",
                    "confidence": 0.99,
                }
            ),
            allowed_actions=("submit",),
            allowed_objects=("claim",),
            allowed_domains=("insurance",),
            allowed_journeys=("claim_submission",),
        )

        with self.assertRaises(MalformedProviderOutputError):
            provider.extract("Transfer funds")

    def test_deterministic_policy_calculates_confidence_and_routes_uncertainty(self) -> None:
        policy = DecisionPolicy()

        self.assertEqual(policy.calculate_confidence(1.0, 0.5, 0.5), 0.7)
        decision = policy.evaluate(0.7, (), 1.0, 0.5, 0.5)
        self.assertEqual(decision.status, ConversionStatus.NEEDS_HUMAN_REVIEW)

    def test_runtime_steps_expand_only_from_approved_pack_template(self) -> None:
        steps = expand_journey("claim_submission", TEST_INSURANCE_PACK)
        configured = next(
            journey
            for journey in TEST_INSURANCE_PACK.journeys
            if journey.identifier == "claim_submission"
        )

        self.assertEqual(
            tuple((step.intent, step.target) for step in steps),
            tuple((step.intent, step.target) for step in configured.steps),
        )
        self.assertTrue(all(step.source == "template" for step in steps))

    def test_evidence_identity_is_digest_bound(self) -> None:
        evidence = SourceEvidence("source-1", "section-1", _DIGEST, "Submit a claim")
        candidate = OntologyCandidate(
            "candidate-1",
            OntologyCandidateKind.JOURNEY,
            "claim_submission",
            ProposalGrounding.EVIDENCE_LINKED,
            (evidence,),
        )

        self.assertEqual(candidate.evidence[0].section_digest, _DIGEST)

    @staticmethod
    def draft(status: PackDraftStatus = PackDraftStatus.CREATED) -> PackDraft:
        return PackDraft("draft-1", "local-demo", "insurance", 1, status, _DIGEST)


if __name__ == "__main__":
    unittest.main()