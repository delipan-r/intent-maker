import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from itirf import (
    AuditEvent,
    ConversionStatus,
    FeedbackAdjustment,
    ReviewCase,
    ReviewHistoryEntry,
    ReviewStatus,
    SqliteClientStore,
    StructuredIntent,
)
from itirf.ports.review import ReviewConflictError


class SqliteStorageTests(unittest.TestCase):
    def case(self, client: str = "client-a") -> ReviewCase:
        return ReviewCase(
            "case-1",
            client,
            StructuredIntent(
                "private", ConversionStatus.NEEDS_HUMAN_REVIEW, False, True, None, None
            ),
            ReviewStatus.PENDING,
            "now",
            "now",
            history=(ReviewHistoryEntry(1, ReviewStatus.PENDING, "user", "now"),),
        )

    def test_review_feedback_and_audit_survive_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "client.sqlite3"
            store = SqliteClientStore(path, "client-a")
            case = self.case()
            store.create(case)
            approved = replace(
                case,
                status=ReviewStatus.APPROVED,
                revision=2,
                history=case.history
                + (ReviewHistoryEntry(2, ReviewStatus.APPROVED, "user", "later"),),
            )
            store.save(approved, 1)
            store.record_feedback(
                FeedbackAdjustment(
                    "feedback-1",
                    "client-a",
                    "domain",
                    "insurance",
                    0.1,
                    "case-1",
                    "approved review",
                )
            )
            store.emit(
                AuditEvent(
                    "client-a", "user", "review.approved", "case-1", "later", "succeeded"
                )
            )
            restored = SqliteClientStore(path, "client-a")
            self.assertEqual(restored.get("case-1"), approved)
            self.assertEqual(len(restored.adjustments(approved.result)), 1)
            self.assertEqual(len(restored.events()), 1)

    def test_store_rejects_foreign_client_and_stale_revision(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "client.sqlite3"
            store = SqliteClientStore(path, "client-a")
            store.create(self.case())
            with self.assertRaises(PermissionError):
                store.create(self.case("client-b"))
            approved = replace(
                self.case(),
                status=ReviewStatus.APPROVED,
                revision=2,
                history=self.case().history
                + (ReviewHistoryEntry(2, ReviewStatus.APPROVED, "user", "later"),),
            )
            store.save(approved, 1)
            with self.assertRaises(ReviewConflictError):
                store.save(approved, 1)
            with self.assertRaises(PermissionError):
                SqliteClientStore(path, "client-b")


if __name__ == "__main__":
    unittest.main()