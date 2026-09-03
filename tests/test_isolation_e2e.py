import ctypes
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from itirf import (
    ArtifactExportService,
    ClientPrincipal,
    ClientStorageFactory,
    ConversionStatus,
    DeploymentBinding,
    ReviewCase,
    ReviewHistoryEntry,
    ReviewStatus,
    StructuredIntent,
    replay_extraction,
    serialize_artifact,
)
from itirf.cli import load_deployment_bundle
from itirf.migration import ClientMigrationManager
from itirf.review import ReviewService


ROOT = Path(__file__).resolve().parents[1]


class TwoDeploymentIsolationTests(unittest.TestCase):
    def create_deployment(self, root: Path, client_identifier: str) -> None:
        shutil.copytree(ROOT / "domains", root / "domains")
        shutil.copytree(ROOT / "policies", root / "policies")
        manifest = json.loads(
            (ROOT / "frameworks" / "default" / "manifest.json").read_text(
                encoding="utf-8"
            )
        )
        manifest["client_identifier"] = client_identifier
        manifest_path = root / "frameworks" / "default" / "manifest.json"
        manifest_path.parent.mkdir(parents=True)
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    @staticmethod
    def review_case(client_identifier: str) -> ReviewCase:
        return ReviewCase(
            "overlapping-case",
            client_identifier,
            StructuredIntent(
                "private",
                ConversionStatus.NEEDS_HUMAN_REVIEW,
                False,
                True,
                None,
                None,
            ),
            ReviewStatus.PENDING,
            "now",
            "now",
            history=(
                ReviewHistoryEntry(1, ReviewStatus.PENDING, "reviewer", "now"),
            ),
        )

    def test_two_deployments_have_zero_runtime_storage_and_export_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            deployment_a = temporary / "deployment-a"
            deployment_b = temporary / "deployment-b"
            self.create_deployment(deployment_a, "client-a")
            self.create_deployment(deployment_b, "client-b")
            bundle_a = load_deployment_bundle(deployment_a)
            bundle_b = load_deployment_bundle(deployment_b)
            self.assertNotEqual(bundle_a.configuration_digest, bundle_b.configuration_digest)

            roles = ("resolver", "reviewer", "replayer", "exporter")
            principal_a = ClientPrincipal("client-a", "user-a", roles, "issuer")
            principal_b = ClientPrincipal("client-b", "user-b", roles, "issuer")
            result_a = bundle_a.build_framework().resolve(
                "Update insurance claim CLM-100", principal=principal_a
            )
            result_b = bundle_b.build_framework().resolve(
                "Update insurance claim CLM-100", principal=principal_b
            )
            self.assertEqual(result_a.metadata.client_identifier, "client-a")
            self.assertEqual(result_b.metadata.client_identifier, "client-b")

            data_root = temporary / "data"
            binding_a = DeploymentBinding(
                "client-a", "client-a", bundle_a.manifest.content_digest
            )
            binding_b = DeploymentBinding(
                "client-b", "client-b", bundle_b.manifest.content_digest
            )
            storage_a = ClientStorageFactory(data_root, binding_a)
            storage_b = ClientStorageFactory(data_root, binding_b)
            reviews_a = storage_a.sqlite_store(bundle_a.manifest.contract_version)
            reviews_b = storage_b.sqlite_store(bundle_b.manifest.contract_version)
            reviews_a.create(self.review_case("client-a"))
            reviews_b.create(self.review_case("client-b"))
            self.assertEqual(reviews_a.get("overlapping-case").client_identifier, "client-a")
            self.assertEqual(reviews_b.get("overlapping-case").client_identifier, "client-b")

            export_a = ArtifactExportService(
                "client-a",
                bundle_a.configuration_digest,
                principal_a,
                storage_a.artifact_store(
                    bundle_a.configuration_digest,
                    bundle_a.manifest.contract_version,
                ),
                reviews_a,
            )
            export_b = ArtifactExportService(
                "client-b",
                bundle_b.configuration_digest,
                principal_b,
                storage_b.artifact_store(
                    bundle_b.configuration_digest,
                    bundle_b.manifest.contract_version,
                ),
                reviews_b,
            )
            export_a.export_structured_intent("overlapping-artifact", result_a)
            export_b.export_structured_intent("overlapping-artifact", result_b)
            self.assertNotEqual(
                export_a.get("overlapping-artifact"),
                export_b.get("overlapping-artifact"),
            )
            with self.assertRaises(PermissionError):
                ArtifactExportService(
                    "client-a",
                    bundle_a.configuration_digest,
                    principal_b,
                    storage_a.artifact_store(
                        bundle_a.configuration_digest,
                        bundle_a.manifest.contract_version,
                    ),
                )
            with self.assertRaises(PermissionError):
                replay_extraction(
                    bundle_a,
                    bundle_a.provider.extract("Update insurance claim CLM-100"),
                    principal_b,
                )

            for identifier in ("overlapping-case", "unknown-case"):
                with self.subTest(identifier=identifier):
                    with self.assertRaises(PermissionError) as denial:
                        ReviewService(
                            reviews_a,
                            "client-a",
                            principal_b,
                        )
                    self.assertEqual(
                        str(denial.exception),
                        "client principal does not match deployment binding",
                    )

    def test_migration_report_tampering_is_rejected_and_rollback_restores_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            deployment = temporary / "deployment"
            self.create_deployment(deployment, "client-a")
            bundle = load_deployment_bundle(deployment)
            data_root = temporary / "data"
            binding = DeploymentBinding(
                "client-a", "client-a", bundle.manifest.content_digest
            )
            principal = ClientPrincipal(
                "client-a", "migration-admin", ("migration-admin",), "issuer"
            )
            manager = ClientMigrationManager(
                data_root,
                binding,
                bundle.configuration_digest,
                bundle.manifest.contract_version,
                principal,
            )
            client_root = data_root / "client-a"
            destination = client_root / "artifacts.json"
            destination.write_bytes(b"previous-data")
            source = temporary / "legacy.json"
            source.write_text(
                json.dumps(
                    [
                        serialize_artifact(
                            {"value": "new"},
                            "generic",
                            "client-a",
                            configuration_digest=bundle.configuration_digest,
                        )
                    ]
                ),
                encoding="utf-8",
            )
            report = manager.migrate(
                "artifacts", source, destination, apply=True
            )
            report_path = (
                client_root / "migrations" / f"{report['report_digest']}.json"
            )
            tampered = dict(report)
            tampered["destination_sha256"] = "0" * 64
            tampered_path = client_root / "migrations" / "tampered.json"
            tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "report integrity"):
                manager.rollback(tampered_path)
            rollback = manager.rollback(report_path)
            self.assertTrue(rollback["rolled_back"])
            self.assertEqual(destination.read_bytes(), b"previous-data")

    def test_migration_rejects_symlinked_destination_component(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            deployment = temporary / "deployment"
            self.create_deployment(deployment, "client-a")
            bundle = load_deployment_bundle(deployment)
            data_root = temporary / "data"
            binding = DeploymentBinding(
                "client-a", "client-a", bundle.manifest.content_digest
            )
            manager = ClientMigrationManager(
                data_root,
                binding,
                bundle.configuration_digest,
                bundle.manifest.contract_version,
                ClientPrincipal(
                    "client-a", "operator", ("migration-admin",), "issuer"
                ),
            )
            outside = temporary / "outside"
            outside.mkdir()
            link = data_root / "client-a" / "linked"
            try:
                link.symlink_to(outside, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"directory symlinks unavailable: {error}")
            source = temporary / "source.json"
            source.write_text("[]", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "symlink|escapes"):
                manager.migrate(
                    "artifacts",
                    source,
                    link / "artifacts.json",
                    apply=True,
                )

    @unittest.skipUnless(os.name == "nt", "Windows junction test")
    def test_migration_rejects_junction_destination_component(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            deployment = temporary / "deployment"
            self.create_deployment(deployment, "client-a")
            bundle = load_deployment_bundle(deployment)
            data_root = temporary / "data"
            manager = ClientMigrationManager(
                data_root,
                DeploymentBinding(
                    "client-a", "client-a", bundle.manifest.content_digest
                ),
                bundle.configuration_digest,
                bundle.manifest.contract_version,
                ClientPrincipal(
                    "client-a", "operator", ("migration-admin",), "issuer"
                ),
            )
            outside = temporary / "outside"
            outside.mkdir()
            link = data_root / "client-a" / "linked"
            result = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                self.skipTest(f"directory junctions unavailable: {result.stderr}")
            source = temporary / "source.json"
            source.write_text("[]", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "junction"):
                manager.migrate(
                    "artifacts",
                    source,
                    link / "artifacts.json",
                    apply=True,
                )

    @unittest.skipUnless(os.name == "nt", "Windows short-path test")
    def test_migration_accepts_client_root_short_path_alias(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary = Path(temporary_directory)
            deployment = temporary / "deployment"
            self.create_deployment(deployment, "client-a")
            bundle = load_deployment_bundle(deployment)
            data_root = temporary / "data"
            manager = ClientMigrationManager(
                data_root,
                DeploymentBinding(
                    "client-a", "client-a", bundle.manifest.content_digest
                ),
                bundle.configuration_digest,
                bundle.manifest.contract_version,
                ClientPrincipal(
                    "client-a", "operator", ("migration-admin",), "issuer"
                ),
            )
            client_root = data_root / "client-a"
            buffer = ctypes.create_unicode_buffer(32768)
            length = ctypes.windll.kernel32.GetShortPathNameW(  # type: ignore[attr-defined]
                str(client_root), buffer, len(buffer)
            )
            if length == 0 or length >= len(buffer):
                self.skipTest("Windows short path is unavailable")
            short_root = Path(buffer.value)
            if str(short_root).casefold() == str(client_root).casefold():
                self.skipTest("Windows 8.3 alias is not enabled for the temporary path")
            source = temporary / "source.json"
            source.write_text("[]", encoding="utf-8")

            report = manager.migrate(
                "artifacts",
                source,
                short_root / "artifacts.json",
            )

            self.assertFalse(report["applied"])


if __name__ == "__main__":
    unittest.main()
