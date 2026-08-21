import tempfile
import unittest
from pathlib import Path

from itirf import AuditEvent, JsonAuditStore


class AuditTests(unittest.TestCase):
    def event(self, resource: str = "case-1") -> AuditEvent:
        return AuditEvent(
            "client-a", "reviewer-1", "review.approved", resource, "now", "succeeded"
        )

    def test_audit_log_is_hash_chained_and_survives_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "audit.jsonl"
            store = JsonAuditStore(path, "client-a")
            store.emit(self.event())
            store.emit(self.event("case-2"))
            restored = JsonAuditStore(path, "client-a").events()
            self.assertEqual(len(restored), 2)
            self.assertEqual(restored[1].previous_digest, restored[0].event_digest)

    def test_audit_rejects_foreign_client_and_log_injection(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = JsonAuditStore(
                Path(temporary_directory) / "audit.jsonl", "client-a"
            )
            with self.assertRaises(PermissionError):
                store.emit(
                    AuditEvent(
                        "client-b",
                        "reviewer",
                        "review.approved",
                        "case",
                        "now",
                        "succeeded",
                    )
                )
        with self.assertRaisesRegex(ValueError, "control"):
            self.event("case\nforged")


if __name__ == "__main__":
    unittest.main()