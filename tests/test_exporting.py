import tempfile
import unittest
from pathlib import Path

from itirf import (
    ArtifactExportService,
    ClientPrincipal,
    ConversionStatus,
    FrameworkMetadata,
    InMemoryAuditStore,
    SqliteArtifactStore,
    StructuredIntent,
)


class ArtifactExportTests(unittest.TestCase):
    def result(self, client: str = "client-a", configuration: str = "config-a"):
        return StructuredIntent(
            "private",
            ConversionStatus.PASSED,
            True,
            False,
            "insurance",
            "claim_submission",
            metadata=FrameworkMetadata(
                "0.9.0",
                "1.6.0",
                "test",
                "1.0.0",
                ("insurance@1.1.0",),
                "default@1.1.0",
                client_identifier=client,
                configuration_digest=configuration,
            ),
        )

    def test_export_requires_matching_client_role_and_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = SqliteArtifactStore(
                Path(temporary_directory) / "artifacts.sqlite3",
                "client-a",
                "config-a",
            )
            principal = ClientPrincipal(
                "client-a", "exporter", ("exporter",), "issuer"
            )
            audit = InMemoryAuditStore("client-a")
            service = ArtifactExportService(
                "client-a", "config-a", principal, store, audit
            )
            serialized = service.export_structured_intent(
                "case-1-structured-intent", self.result()
            )
            self.assertEqual(service.get("case-1-structured-intent"), serialized)
            self.assertEqual(audit.events()[-1].action, "export.structured_intent")
            with self.assertRaises(PermissionError):
                service.export_structured_intent(
                    "foreign", self.result("client-b", "config-a")
                )
            with self.assertRaises(PermissionError):
                ArtifactExportService(
                    "client-a",
                    "config-a",
                    ClientPrincipal("client-b", "user", ("exporter",), "issuer"),
                    store,
                )


if __name__ == "__main__":
    unittest.main()