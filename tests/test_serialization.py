import json
import tempfile
import unittest
from pathlib import Path

from itirf import (
    ConversionStatus,
    FrameworkMetadata,
    Phase2Handoff,
    ReviewCase,
    ReviewHistoryEntry,
    ReviewStatus,
    StructuredIntent,
    deserialize_review_case,
    deserialize_structured_intent,
    migrate_artifact,
    semantic_diff,
    serialize_artifact,
    serialize_phase2_handoff,
    serialize_structured_intent,
)
from itirf.adapters.review_repository import JsonReviewRepository


class SerializationTests(unittest.TestCase):
    def review_case(self) -> ReviewCase:
        result = StructuredIntent(
            "secret text",
            ConversionStatus.NEEDS_HUMAN_REVIEW,
            False,
            True,
            None,
            None,
            metadata=FrameworkMetadata(
                "0.9.0",
                "1.6.0",
                "test",
                "1.0.0",
                ("insurance@1.1.0",),
                "default@1.1.0",
                client_identifier="local-demo",
                configuration_digest="a" * 64,
            ),
        )
        history = (ReviewHistoryEntry(1, ReviewStatus.PENDING, "system", "now"),)
        return ReviewCase(
            "case-1", "local-demo", result, ReviewStatus.PENDING, "now", "now", 1, history
        )

    def test_review_case_round_trips_and_detects_tampering(self) -> None:
        serialized = serialize_artifact(
            self.review_case(), "review_case", "local-demo"
        )
        self.assertEqual(
            deserialize_review_case(serialized, "local-demo"), self.review_case()
        )
        data = json.loads(serialized)
        data["payload"]["identifier"] = "changed"
        with self.assertRaisesRegex(ValueError, "integrity"):
            deserialize_review_case(json.dumps(data), "local-demo")

    def test_redacted_result_omits_source_text(self) -> None:
        result = self.review_case().result
        serialized = serialize_structured_intent(result, redact=True)
        self.assertNotIn("secret text", serialized)
        self.assertIn("[REDACTED]", serialized)
        self.assertEqual(
            deserialize_structured_intent(serialized, "local-demo").source_text,
            "[REDACTED]",
        )

    def test_structured_intent_round_trips(self) -> None:
        serialized = serialize_structured_intent(self.review_case().result)
        self.assertEqual(
            deserialize_structured_intent(serialized, "local-demo"),
            self.review_case().result,
        )

    def test_noneligible_handoff_is_rejected(self) -> None:
        handoff = Phase2Handoff(
            "1.6.0", False, ConversionStatus.NEEDS_HUMAN_REVIEW, None, None
        )
        with self.assertWarns(DeprecationWarning):
            with self.assertRaisesRegex(ValueError, "eligible"):
                serialize_phase2_handoff(handoff, "local-demo")

    def test_standalone_handoff_serialization_is_deprecated(self) -> None:
        handoff = Phase2Handoff(
            "1.6.0", True, ConversionStatus.PASSED, "insurance", "claim_submission"
        )
        with self.assertWarnsRegex(DeprecationWarning, "structured-intent"):
            serialized = serialize_phase2_handoff(handoff, "local-demo")
        self.assertIn('"artifact_type":"phase2_handoff"', serialized)

    def test_json_repository_survives_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "reviews.json"
            JsonReviewRepository(path, "local-demo").create(self.review_case())
            loaded = JsonReviewRepository(path, "local-demo").get("case-1")
            self.assertEqual(loaded, self.review_case())

    def test_resolved_final_result_survives_repository_restart(self) -> None:
        original = self.review_case().result
        final = StructuredIntent(
            "secret text", ConversionStatus.PASSED, True, False, "insurance", "claim_update"
        )
        history = (
            ReviewHistoryEntry(1, ReviewStatus.PENDING, "system", "now"),
            ReviewHistoryEntry(2, ReviewStatus.RESOLVED, "reviewer", "later"),
        )
        case = ReviewCase(
            "case-resolved",
            "local-demo",
            original,
            ReviewStatus.RESOLVED,
            "now",
            "later",
            2,
            history,
            final,
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "reviews.json"
            JsonReviewRepository(path, "local-demo").create(case)
            loaded = JsonReviewRepository(path, "local-demo").get(case.identifier)

        self.assertEqual(loaded, case)
        self.assertEqual(loaded.final_result, final)

    def test_semantic_diff_reports_changed_fields(self) -> None:
        changed = StructuredIntent(
            "secret text", ConversionStatus.PASSED, True, False, "insurance", None
        )
        differences = semantic_diff(self.review_case().result, changed)
        self.assertIn("conversion_status", differences)
        self.assertIn("domain", differences)

    def test_migrate_legacy_artifact_to_1_8_assigns_client_and_integrity(self) -> None:
        legacy = json.dumps(
            {
                "artifact_type": "structured_intent",
                "artifact_version": "1.6.0",
                "contract_version": "1.6.0",
                "configuration_digest": "config",
                "payload": {"source_text": "legacy"},
                "integrity_digest": "legacy-digest",
            }
        )

        migrated = json.loads(migrate_artifact(legacy, "local-demo"))

        self.assertEqual(migrated["artifact_version"], "1.8.0")
        self.assertEqual(migrated["client_identifier"], "local-demo")
        self.assertNotEqual(migrated["integrity_digest"], "legacy-digest")
        self.assertEqual(migrated["payload"], {"source_text": "legacy"})

    def test_migration_rejects_unsupported_source_and_target_versions(self) -> None:
        unsupported = json.dumps(
            {
                "artifact_version": "1.5.0",
                "payload": {},
            }
        )
        with self.assertRaisesRegex(ValueError, "source artifact version"):
            migrate_artifact(unsupported, "local-demo")
        with self.assertRaisesRegex(ValueError, "migration target"):
            migrate_artifact(unsupported, "local-demo", "2.0.0")

    def test_artifact_rejects_foreign_client_before_decoding(self) -> None:
        serialized = serialize_artifact(
            self.review_case(), "review_case", "client-a"
        )
        with self.assertRaises(PermissionError):
            deserialize_review_case(serialized, "client-b")

    def test_artifact_rejects_foreign_configuration_before_payload_validation(self) -> None:
        data = json.loads(
            serialize_artifact(
                self.review_case(),
                "review_case",
                "local-demo",
                configuration_digest="configuration-a",
            )
        )
        data["payload"] = "not-an-object"
        with self.assertRaisesRegex(PermissionError, "configuration"):
            deserialize_review_case(
                json.dumps(data),
                "local-demo",
                "configuration-b",
            )

    def test_artifact_rejects_invalid_contract_before_payload_validation(self) -> None:
        data = json.loads(
            serialize_artifact(self.review_case(), "review_case", "local-demo")
        )
        data["contract_version"] = "not-a-version"
        data["payload"] = "not-an-object"
        with self.assertRaisesRegex(ValueError, "contract version"):
            deserialize_review_case(json.dumps(data), "local-demo")

    def test_migration_rejects_conflicting_nested_payload_owner(self) -> None:
        envelope = json.loads(
            serialize_artifact(self.review_case(), "review_case", "local-demo")
        )
        envelope["artifact_version"] = "1.7.0"
        envelope.pop("client_identifier")
        envelope["payload"]["client_identifier"] = "client-b"
        with self.assertRaises(PermissionError):
            migrate_artifact(json.dumps(envelope), "client-a")


if __name__ == "__main__":
    unittest.main()