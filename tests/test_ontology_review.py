import tempfile
import unittest
from pathlib import Path

from itirf import ClientPrincipal, load_domain_pack
from itirf.contracts import OntologyCandidate, OntologyCandidateKind, ProposalGrounding
from itirf.ingestion import SourceIngestionService
from itirf.pack_builder import (
    InMemoryPackDraftRepository,
    OntologyReviewService,
    compare_proposals_to_definition,
    definition_from_domain_pack,
    pack_definition_from_mapping,
    pack_definition_to_mapping,
)
from itirf.ports.ontology_provider import OntologyProposalBatch
from tests.support import ROOT


class OntologyReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.curator = ClientPrincipal(
            "local-demo", "curator", ("ontology-curator", "ontology-approver"), "test"
        )
        ingestion = SourceIngestionService("local-demo", self.curator)
        self.source = ingestion.ingest("requirements.txt", b"Submit an insurance claim")
        self.repository = InMemoryPackDraftRepository("local-demo")
        self.service = OntologyReviewService(
            self.repository, "local-demo", self.curator, now=lambda: "now"
        )

    def test_two_distinct_approvers_are_required_before_validation(self) -> None:
        self.service.create("draft-1", "insurance", (self.source,))
        self.service.record_proposals(
            "draft-1", OntologyProposalBatch((), (), "test-provider", "1.0.0")
        )
        definition = definition_from_domain_pack(
            load_domain_pack(ROOT / "domains" / "insurance"), "1.2.0"
        )
        self.service.set_definition("draft-1", definition)
        first = self.service.approve("draft-1")
        self.assertEqual(first.draft.status.value, "FIRST_APPROVED")
        with self.assertRaisesRegex(PermissionError, "distinct approver"):
            self.service.approve("draft-1")

        second_principal = ClientPrincipal(
            "local-demo", "approver-2", ("ontology-curator", "ontology-approver"), "test"
        )
        second_service = OntologyReviewService(
            self.repository, "local-demo", second_principal, now=lambda: "later"
        )
        second = second_service.approve("draft-1")
        self.assertEqual(second.draft.status.value, "SECOND_APPROVED")
        with tempfile.TemporaryDirectory() as temporary_directory:
            validated, pack = second_service.validate("draft-1", temporary_directory)
        self.assertEqual(validated.draft.status.value, "VALIDATED")
        self.assertEqual(pack.version, "1.2.0")

    def test_edit_invalidates_prior_approval(self) -> None:
        self.service.create("draft-1", "insurance", (self.source,))
        self.service.record_proposals(
            "draft-1", OntologyProposalBatch((), (), "test-provider", "1.0.0")
        )
        pack = load_domain_pack(ROOT / "domains" / "insurance")
        first_definition = definition_from_domain_pack(pack, "1.2.0")
        self.service.set_definition("draft-1", first_definition)
        self.service.approve("draft-1")
        self.service.require_changes("draft-1")
        revised = self.service.set_definition(
            "draft-1", definition_from_domain_pack(pack, "1.2.1")
        )
        self.assertEqual(revised.approvals, ())
        self.assertEqual(revised.draft.status.value, "IN_REVIEW")

    def test_reviewed_definition_round_trips_and_exposes_proposal_diff(self) -> None:
        definition = definition_from_domain_pack(
            load_domain_pack(ROOT / "domains" / "insurance"), "1.2.0"
        )
        restored = pack_definition_from_mapping(pack_definition_to_mapping(definition))
        self.assertEqual(restored, definition)
        proposals = OntologyProposalBatch(
            (
                OntologyCandidate(
                    "candidate-action", OntologyCandidateKind.ACTION, "submit",
                    ProposalGrounding.AI_INFERRED_REQUIRES_SME_AUTHORSHIP,
                ),
                OntologyCandidate(
                    "candidate-object", OntologyCandidateKind.BUSINESS_OBJECT,
                    "unsupported object",
                    ProposalGrounding.AI_INFERRED_REQUIRES_SME_AUTHORSHIP,
                ),
            ),
            (),
            "test-provider",
            "1.0.0",
        )
        differences = compare_proposals_to_definition(proposals, restored)
        self.assertEqual(differences["ACTION"]["accepted"], ("submit",))
        self.assertEqual(
            differences["BUSINESS_OBJECT"]["rejected"], ("unsupported object",)
        )
        invalid = pack_definition_to_mapping(definition)
        invalid["unexpected"] = True
        with self.assertRaisesRegex(ValueError, "unknown pack definition fields"):
            pack_definition_from_mapping(invalid)


if __name__ == "__main__":
    unittest.main()