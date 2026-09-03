import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from itirf import ClientStorageFactory, DeploymentBinding, SqliteArtifactStore


class ClientStorageTests(unittest.TestCase):
    def test_factory_namespaces_review_and_feedback_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            factory = ClientStorageFactory(
                temporary_directory,
                DeploymentBinding("client-a", "client-a", "a" * 64),
            )
            self.assertEqual(factory.client_root.name, "client-a")
            self.assertIsNotNone(factory.review_repository())
            self.assertIsNotNone(factory.feedback_store())

    def test_factory_namespaces_artifacts_by_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            factory = ClientStorageFactory(
                temporary_directory,
                DeploymentBinding("client-a", "client-a", "a" * 64),
            )

            first = factory.artifact_store("configuration-a")
            second = factory.artifact_store("configuration-b")

            self.assertEqual(first.list(), ())
            self.assertEqual(second.list(), ())
            self.assertEqual(
                len(tuple(factory.client_root.glob("artifacts-*.sqlite3"))),
                2,
            )

    def test_factory_preserves_matching_legacy_artifact_store(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            factory = ClientStorageFactory(
                temporary_directory,
                DeploymentBinding("client-a", "client-a", "a" * 64),
            )
            legacy_path = factory.client_root / "artifacts.sqlite3"
            legacy = SqliteArtifactStore(
                legacy_path, "client-a", "configuration-a"
            )

            self.assertEqual(
                factory.artifact_store("configuration-a").list(), legacy.list()
            )
            self.assertEqual(factory.artifact_store("configuration-b").list(), ())

    def test_binding_rejects_path_traversal_namespace(self) -> None:
        with self.assertRaisesRegex(ValueError, "path-safe"):
            DeploymentBinding("client-a", "../client-b", "a" * 64)

    def test_factory_rejects_in_root_namespace_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            (root / "client-b").mkdir()
            try:
                (root / "client-a").symlink_to(
                    root / "client-b", target_is_directory=True
                )
            except OSError as error:
                self.skipTest(f"directory symlinks unavailable: {error}")
            with self.assertRaisesRegex(ValueError, "symlink"):
                ClientStorageFactory(
                    root,
                    DeploymentBinding("client-a", "client-a", "a" * 64),
                )

    @unittest.skipUnless(os.name == "nt", "Windows junction test")
    def test_factory_rejects_namespace_junction(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            target = root / "client-b"
            target.mkdir()
            result = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(root / "client-a"), str(target)],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                self.skipTest(f"directory junctions unavailable: {result.stderr}")
            with self.assertRaisesRegex(ValueError, "junction"):
                ClientStorageFactory(
                    root,
                    DeploymentBinding("client-a", "client-a", "a" * 64),
                )


if __name__ == "__main__":
    unittest.main()