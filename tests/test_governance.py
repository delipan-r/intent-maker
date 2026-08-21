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


if __name__ == "__main__":
    unittest.main()