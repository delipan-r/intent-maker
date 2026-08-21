import os
import tempfile
import unittest
from pathlib import Path

from itirf import (
    ClientStorageFactory,
    ConversionStatus,
    DeploymentBinding,
    ReviewCase,
    ReviewHistoryEntry,
    ReviewStatus,
    StructuredIntent,
)


class ClientIsolationTests(unittest.TestCase):
    def case(self, client_identifier: str) -> ReviewCase:
        return ReviewCase(
            "shared-id",
            client_identifier,
            StructuredIntent(
                "private intent",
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

    def test_separate_client_namespaces_allow_overlapping_record_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            first = ClientStorageFactory(
                temporary_directory,
                DeploymentBinding("client-a", "client-a", "a" * 64),
            ).review_repository()
            second = ClientStorageFactory(
                temporary_directory,
                DeploymentBinding("client-b", "client-b", "b" * 64),
            ).review_repository()
            first.create(self.case("client-a"))
            second.create(self.case("client-b"))
            self.assertEqual(first.get("shared-id").client_identifier, "client-a")
            self.assertEqual(second.get("shared-id").client_identifier, "client-b")
            with self.assertRaises(PermissionError):
                first.create(self.case("client-b"))

    def test_storage_factory_rejects_namespace_symlink_escape(self) -> None:
        with tempfile.TemporaryDirectory() as root_directory:
            with tempfile.TemporaryDirectory() as outside_directory:
                link = Path(root_directory) / "client-a"
                try:
                    os.symlink(outside_directory, link, target_is_directory=True)
                except OSError as error:
                    self.skipTest(f"directory symlinks unavailable: {error}")
                with self.assertRaisesRegex(ValueError, "symlink|escapes"):
                    ClientStorageFactory(
                        root_directory,
                        DeploymentBinding("client-a", "client-a", "a" * 64),
                    )


if __name__ == "__main__":
    unittest.main()