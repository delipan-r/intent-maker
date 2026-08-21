import tempfile
import unittest
from pathlib import Path

from itirf import SqliteArtifactStore, serialize_artifact


class ArtifactStoreTests(unittest.TestCase):
    def artifact(self, client: str, configuration: str, value: str = "value") -> str:
        return serialize_artifact(
            {"value": value},
            "test_artifact",
            client,
            configuration_digest=configuration,
        )

    def test_store_is_bound_to_client_and_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "artifacts.sqlite3"
            store = SqliteArtifactStore(path, "client-a", "configuration-a")
            serialized = self.artifact("client-a", "configuration-a")
            store.save("artifact-1", serialized)
            self.assertEqual(store.list(), ("artifact-1",))
            self.assertEqual(store.get("artifact-1"), serialized)
            with self.assertRaises(PermissionError):
                store.save(
                    "foreign-client",
                    self.artifact("client-b", "configuration-a"),
                )
            with self.assertRaises(PermissionError):
                store.save(
                    "foreign-configuration",
                    self.artifact("client-a", "configuration-b"),
                )
            with self.assertRaises(PermissionError):
                SqliteArtifactStore(path, "client-b", "configuration-a")

    def test_store_rejects_unsafe_identifiers_and_tampered_payloads(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = SqliteArtifactStore(
                Path(temporary_directory) / "artifacts.sqlite3",
                "client-a",
                "configuration-a",
            )
            with self.assertRaisesRegex(ValueError, "path-safe"):
                store.save("../escape", self.artifact("client-a", "configuration-a"))
            tampered = self.artifact("client-a", "configuration-a").replace(
                '"value":"value"', '"value":"changed"'
            )
            with self.assertRaisesRegex(ValueError, "integrity"):
                store.save("tampered", tampered)


if __name__ == "__main__":
    unittest.main()