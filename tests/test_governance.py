import copy
import unittest

from itirf import validate_production_release_evidence


class ProductionGovernanceTests(unittest.TestCase):
    def evidence(self):
        return {
            "schema_version": "1.0",
            "client_identifier": "client-a",
            "target_version": "1.0.0",
            "production_storage": {
                "adapter": "approved-sql",
                "encryption_at_rest": True,
                "backup_restore_tested": True,
                "tested_at": "2026-08-20T00:00:00Z",
            },
            "canary": {
                "completed": True,
                "rollback_rehearsed": True,
                "completed_at": "2026-08-20T00:00:00Z",
                "report_digest": "a" * 64,
            },
            "client_acceptance": {
                "accepted": True,
                "accepted_by": "client-owner",
                "accepted_at": "2026-08-20T00:00:00Z",
            },
            "security_review": {
                "completed": True,
                "independent": True,
                "reviewer": "security-reviewer",
                "completed_at": "2026-08-20T00:00:00Z",
                "report_digest": "b" * 64,
                "unresolved_high": 0,
                "unresolved_critical": 0,
            },
        }

    def test_complete_evidence_passes(self) -> None:
        result = validate_production_release_evidence(self.evidence(), "client-a")
        self.assertEqual(result.target_version, "1.0.0")

    def test_missing_acceptance_foreign_client_and_findings_fail_closed(self) -> None:
        cases = []
        missing_acceptance = copy.deepcopy(self.evidence())
        missing_acceptance["client_acceptance"]["accepted"] = False
        cases.append(missing_acceptance)
        findings = copy.deepcopy(self.evidence())
        findings["security_review"]["unresolved_high"] = 1
        cases.append(findings)
        for evidence in cases:
            with self.subTest(evidence=evidence):
                with self.assertRaises(ValueError):
                    validate_production_release_evidence(evidence, "client-a")
        with self.assertRaises(PermissionError):
            validate_production_release_evidence(self.evidence(), "client-b")

    def test_partial_and_malformed_evidence_fails_closed(self) -> None:
        cases = {
            "unsupported schema": ("schema_version", "2.0"),
            "missing storage": ("production_storage", None),
            "string boolean": ("production_storage.encryption_at_rest", "true"),
            "incomplete canary": ("canary.completed", False),
            "rollback not rehearsed": ("canary.rollback_rehearsed", False),
            "missing accepter": ("client_acceptance.accepted_by", None),
            "dependent review": ("security_review.independent", False),
            "invalid digest length": ("canary.report_digest", "a" * 63),
            "invalid digest characters": ("security_review.report_digest", "g" * 64),
            "unresolved critical": ("security_review.unresolved_critical", 1),
        }
        for name, (path, replacement) in cases.items():
            with self.subTest(name=name):
                evidence = copy.deepcopy(self.evidence())
                container = evidence
                parts = path.split(".")
                for part in parts[:-1]:
                    container = container[part]
                if replacement is None and len(parts) == 1:
                    del container[parts[-1]]
                else:
                    container[parts[-1]] = replacement
                with self.assertRaises((TypeError, ValueError)):
                    validate_production_release_evidence(evidence, "client-a")

    def test_timestamps_must_be_rfc3339_with_timezone(self) -> None:
        for timestamp in (
            "not-a-date",
            "2026-08-20T00:00:00",
            "2026-08-20 00:00:00+00:00",
            "",
        ):
            with self.subTest(timestamp=timestamp):
                evidence = self.evidence()
                evidence["canary"]["completed_at"] = timestamp
                with self.assertRaisesRegex(ValueError, "timestamp|timezone|required"):
                    validate_production_release_evidence(evidence, "client-a")

    def test_extra_nested_field_is_rejected(self) -> None:
        evidence = self.evidence()
        evidence["canary"]["unverified_note"] = "ignored"
        with self.assertRaisesRegex(ValueError, "fields are invalid"):
            validate_production_release_evidence(evidence, "client-a")


if __name__ == "__main__":
    unittest.main()