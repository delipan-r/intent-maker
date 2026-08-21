import tempfile
import unittest
from pathlib import Path

from itirf import ClientPrincipal
from itirf.ingestion import SourceIngestionService
from itirf.pack_builder import JsonPackDraftRepository, OntologyReviewService
from itirf.ports.ontology_provider import OntologyProposalBatch


class PackDraftRepositoryTests(unittest.TestCase):
    def test_proposals_survive_repository_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "drafts.json"
            principal = ClientPrincipal(
                "client-a", "curator", ("ontology-curator",), "test"
            )
            source = SourceIngestionService("client-a", principal).ingest(
                "requirements.txt", b"Submit a claim"
            )
            repository = JsonPackDraftRepository(path, "client-a")
            service = OntologyReviewService(repository, "client-a", principal)
            service.create("draft-1", "insurance", (source,))
            service.record_proposals(
                "draft-1", OntologyProposalBatch((), (), "test", "1.0")
            )

            restored = JsonPackDraftRepository(path, "client-a").get("draft-1")
            self.assertIsNotNone(restored.proposals)
            self.assertEqual(restored.proposals.provider_name, "test")


if __name__ == "__main__":
    unittest.main()