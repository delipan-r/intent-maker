import unittest
from pathlib import Path

from itirf import (
    ConversionStatus,
    ClientPrincipal,
    ReviewerCorrection,
    ReviewCase,
    ReviewHistoryEntry,
    ReviewStatus,
    StructuredIntent,
    DomainPackRegistry,
    PolicyRegistry,
    compile_runtime_bundle,
    load_domain_pack,
    load_framework_manifest,
    load_policy_pack,
)
from itirf.adapters import create_default_provider_registry
from itirf.adapters.review_repository import InMemoryReviewRepository
from itirf.ports.review import ReviewConflictError
from itirf.review import ReviewService


class ReviewLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repository = InMemoryReviewRepository("local-demo")
        timestamps = iter(("2026-01-01T00:00:00Z", "2026-01-01T00:01:00Z", "2026-01-01T00:02:00Z"))
        self.service = ReviewService(
            self.repository,
            "local-demo",
            ClientPrincipal(
                "local-demo", "reviewer-1", ("reviewer",), "test-issuer"
            ),
            now=lambda: next(timestamps),
            identifier_factory=lambda: "case-1",
        )
        self.result = StructuredIntent(
            "ambiguous intent",
            ConversionStatus.NEEDS_HUMAN_REVIEW,
            False,
            True,
            None,
            None,
        )

    def test_create_approve_and_archive_preserve_history(self) -> None:
        case = self.service.create(self.result)
        approved = self.service.approve(
            case.identifier,
            (ReviewerCorrection("domain", None, "insurance"),),
            "confirmed",
        )
        archived = self.service.archive(case.identifier)

        self.assertEqual(archived.status, ReviewStatus.ARCHIVED)
        self.assertEqual(archived.revision, 3)
        self.assertEqual(
            tuple(entry.status for entry in archived.history),
            (ReviewStatus.PENDING, ReviewStatus.APPROVED, ReviewStatus.ARCHIVED),
        )
        self.assertEqual(approved.history[-1].corrections[0].field, "domain")

    def test_reject_requires_reason_and_prevents_second_decision(self) -> None:
        case = self.service.create(self.result)
        with self.assertRaisesRegex(ValueError, "reason"):
            self.service.reject(case.identifier, " ")
        self.service.reject(case.identifier, "not valid")
        with self.assertRaisesRegex(ValueError, "already decided"):
            self.service.approve(case.identifier)

    def test_repository_rejects_duplicate_and_stale_writes(self) -> None:
        case = self.service.create(self.result)
        with self.assertRaises(ReviewConflictError):
            self.repository.create(case)
        approved = self.service.approve(case.identifier)
        with self.assertRaisesRegex(ReviewConflictError, "stale"):
            self.repository.save(approved, expected_revision=1)

    def test_non_review_result_cannot_create_case(self) -> None:
        passed = StructuredIntent("text", ConversionStatus.PASSED, True, False, None, None)
        with self.assertRaisesRegex(ValueError, "review-required"):
            self.service.create(passed)

    def test_terminal_decision_is_sent_to_optional_sink(self) -> None:
        recorded = []

        class Sink:
            def record(self, result):
                recorded.append(result)

        service = ReviewService(
            InMemoryReviewRepository("local-demo"),
            "local-demo",
            ClientPrincipal(
                "local-demo", "reviewer", ("reviewer",), "test-issuer"
            ),
            now=lambda: "now",
            identifier_factory=lambda: "case-sink",
            decision_sink=Sink(),
        )
        case = service.create(self.result)
        service.approve(case.identifier)

        self.assertEqual(recorded, [self.result])

    def test_approved_corrections_reresolve_to_eligible_final_result(self) -> None:
        root = Path(__file__).resolve().parents[1]
        domains = DomainPackRegistry()
        for directory in sorted((root / "domains").iterdir()):
            domains.register(load_domain_pack(directory))
        policies = PolicyRegistry().register(
            load_policy_pack(root / "policies" / "default" / "policy.json")
        )
        bundle = compile_runtime_bundle(
            load_framework_manifest(root / "frameworks" / "default" / "manifest.json"),
            create_default_provider_registry(),
            domains,
            policies,
        )
        principal = ClientPrincipal(
            "local-demo",
            "reviewer",
            ("reviewer", "resolver", "replayer"),
            "test-issuer",
        )
        original = bundle.build_framework().resolve(
            "Update insurance claim CLM-100", principal=principal
        )
        self.assertEqual(
            original.conversion_status, ConversionStatus.NEEDS_HUMAN_REVIEW
        )
        repository = InMemoryReviewRepository("local-demo")
        service = ReviewService(
            repository,
            "local-demo",
            principal,
            now=lambda: "2026-01-01T00:00:00Z",
            identifier_factory=lambda: "case-update",
        )
        case = service.create(original)
        approved = service.approve(
            case.identifier,
            (
                ReviewerCorrection(
                    "source_text",
                    original.source_text,
                    "Update insurance claim CLM-100 with corrected details",
                ),
                ReviewerCorrection("domain", original.domain, "insurance"),
                ReviewerCorrection("journey", original.journey, "claim_update"),
                ReviewerCorrection("business_action", None, "update"),
                ReviewerCorrection("business_object", None, "claim"),
                ReviewerCorrection(
                    "expected_outcome", None, "Claim changes are saved"
                ),
            ),
            "Confirmed update journey",
        )

        resolved = service.resolve_approved(approved.identifier, bundle)

        self.assertEqual(resolved.status, ReviewStatus.RESOLVED)
        self.assertIsNotNone(resolved.final_result)
        assert resolved.final_result is not None
        self.assertTrue(resolved.final_result.ready_for_rag_retrieval)
        self.assertEqual(resolved.final_result.domain, "insurance")
        self.assertEqual(resolved.final_result.journey, "claim_update")
        self.assertEqual(
            resolved.final_result.expected_results[0].description,
            "Claim changes are saved",
        )
        self.assertEqual(
            tuple(correction.field for correction in approved.history[-1].corrections),
            (
                "source_text",
                "domain",
                "journey",
                "business_action",
                "business_object",
                "expected_outcome",
            ),
        )
        self.assertTrue(resolved.final_result.steps)
        self.assertTrue(resolved.final_result.phase2_handoff.eligible)

    def test_reresolution_requires_approval(self) -> None:
        class Bundle:
            class manifest:
                client_identifier = "local-demo"

        case = self.service.create(self.result)
        with self.assertRaisesRegex(ValueError, "approved"):
            self.service.resolve_approved(case.identifier, Bundle())

    def test_repository_rejects_foreign_client_case(self) -> None:
        foreign = ReviewCase(
            "foreign-case",
            "client-b",
            self.result,
            ReviewStatus.PENDING,
            "now",
            "now",
            history=(ReviewHistoryEntry(1, ReviewStatus.PENDING, "system", "now"),),
        )
        with self.assertRaises(PermissionError):
            self.repository.create(foreign)

    def test_service_rejects_foreign_or_unprivileged_principal(self) -> None:
        for principal in (
            ClientPrincipal("client-b", "reviewer", ("reviewer",), "issuer"),
            ClientPrincipal("local-demo", "viewer", ("viewer",), "issuer"),
        ):
            with self.subTest(principal=principal.subject):
                with self.assertRaises(PermissionError):
                    ReviewService(self.repository, "local-demo", principal)


if __name__ == "__main__":
    unittest.main()