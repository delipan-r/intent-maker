import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from itirf import ClientPrincipal, load_domain_pack
from itirf.evaluation import EvaluationReport
from itirf.ingestion import SourceIngestionService
from itirf.pack_builder import InMemoryPackDraftRepository, OntologyReviewService, definition_from_domain_pack
from itirf.pack_publisher import PrivatePackPublisher
from itirf.ports.ontology_provider import OntologyProposalBatch
from tests.support import ROOT


class PackPublicationTests(unittest.TestCase):
    def test_validated_pack_is_published_and_can_be_rolled_back(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            deployment = Path(temporary_directory)
            shutil.copytree(ROOT / "frameworks", deployment / "frameworks")
            shutil.copytree(ROOT / "domains", deployment / "domains")
            shutil.copytree(ROOT / "policies", deployment / "policies")
            repository = InMemoryPackDraftRepository("local-demo")
            first = ClientPrincipal(
                "local-demo", "approver-1",
                ("ontology-curator", "ontology-approver", "ontology-publisher"), "test"
            )
            second = ClientPrincipal(
                "local-demo", "approver-2", ("ontology-curator", "ontology-approver"), "test"
            )
            source = SourceIngestionService("local-demo", first).ingest(
                "requirements.txt", b"Submit an insurance claim"
            )
            service = OntologyReviewService(repository, "local-demo", first, now=lambda: "now")
            service.create("draft-1", "insurance", (source,))
            service.record_proposals("draft-1", OntologyProposalBatch((), (), "test", "1.0"))
            service.set_definition(
                "draft-1",
                definition_from_domain_pack(load_domain_pack(ROOT / "domains" / "insurance"), "1.2.0"),
            )
            service.approve("draft-1")
            second_service = OntologyReviewService(repository, "local-demo", second, now=lambda: "later")
            second_service.approve("draft-1")
            with tempfile.TemporaryDirectory() as stage:
                second_service.validate("draft-1", stage)

            publisher = PrivatePackPublisher(
                deployment, repository, "local-demo", first, now=lambda: "published"
            )
            report = EvaluationReport(10, 1.0, 1.0, 0.0, 0.0, 0.0)
            published = publisher.publish(
                "draft-1", report, checkpoint_digest="c" * 64
            )
            self.assertEqual(published.draft.status.value, "PUBLISHED")
            manifest_path = deployment / "frameworks" / "default" / "manifest.json"
            manifest = json.loads(manifest_path.read_text())
            insurance = next(item for item in manifest["domain_packs"] if item["identifier"] == "insurance")
            self.assertEqual(insurance["version"], "1.2.0")
            self.assertTrue((deployment / "domains" / "insurance" / "1.2.0" / "manifest.json").exists())
            evidence_path = (
                deployment / "releases" / "private-packs" / "insurance" / "1.2.0.json"
            )
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            evidence_digest = evidence.pop("evidence_digest")
            self.assertEqual(evidence["approvers"], ["approver-1", "approver-2"])
            self.assertEqual(evidence["checkpoint_digest"], "c" * 64)
            self.assertEqual(evidence["evaluation"]["case_count"], 10)
            self.assertEqual(
                evidence_digest,
                hashlib.sha256(
                    json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest(),
            )

            shutil.copytree(
                deployment / "domains" / "insurance" / "1.2.0",
                deployment / "domains" / "insurance" / "1.1.0",
            )
            old_manifest = deployment / "domains" / "insurance" / "1.1.0" / "manifest.json"
            old_value = json.loads(old_manifest.read_text())
            old_value["version"] = "1.1.0"
            old_manifest.write_text(json.dumps(old_value))
            publisher.rollback("insurance", "1.1.0")
            rolled_back = json.loads(manifest_path.read_text())
            insurance = next(item for item in rolled_back["domain_packs"] if item["identifier"] == "insurance")
            self.assertEqual(insurance["version"], "1.1.0")

    def test_quality_gate_blocks_publication(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            principal = ClientPrincipal(
                "local-demo", "publisher", ("ontology-publisher",), "test"
            )
            publisher = PrivatePackPublisher(
                temporary_directory,
                InMemoryPackDraftRepository("local-demo"),
                "local-demo",
                principal,
            )
            with self.assertRaisesRegex(ValueError, "semantic quality gates"):
                publisher.publish(
                    "missing",
                    EvaluationReport(1, 0.0, 0.0, 1.0, 1.0, 1.0),
                    checkpoint_digest="c" * 64,
                )


if __name__ == "__main__":
    unittest.main()