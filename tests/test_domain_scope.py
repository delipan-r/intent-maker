import unittest

from itirf import (
    ConversionStatus,
    DomainPack,
    ExtractedIntent,
    IntentFrameworkBuilder,
    IntentMode,
    IntentStep,
    JourneyDefinition,
)
from itirf.ports import MalformedProviderOutputError, ProviderUnavailableError
from itirf.providers import MockInsuranceProvider


def pack(identifier: str, term: str) -> DomainPack:
    return DomainPack(
        identifier,
        "1.0.0",
        {term: 10, "request": 10},
        (
            JourneyDefinition(
                f"{identifier}_submission",
                "submit",
                "request",
                (IntentStep("submit", f"{identifier} request"),),
            ),
        ),
    )


class RequestProvider:
    def extract(self, text: str) -> ExtractedIntent:
        return ExtractedIntent(
            text,
            IntentMode.HIGH_LEVEL_JOURNEY,
            "submit",
            "request",
            confidence=0.95,
        )


class DomainScopeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.framework = (
            IntentFrameworkBuilder()
            .with_provider(RequestProvider())
            .add_domain_pack(pack("alpha", "alpha"))
            .add_domain_pack(pack("beta", "beta"))
            .build()
        )

    def test_scope_filters_candidates_and_metadata(self) -> None:
        result = self.framework.resolve(
            "Submit an alpha beta request", domain_scope=("beta",)
        )

        self.assertEqual(result.domain, "beta")
        self.assertEqual([candidate.identifier for candidate in result.domain_candidates], ["beta"])
        self.assertEqual(result.metadata.domain_packs, ("beta@1.0.0",))  # type: ignore[union-attr]

    def test_unrestricted_cross_domain_tie_requires_review(self) -> None:
        result = self.framework.resolve("Submit an alpha beta request")

        self.assertEqual(result.conversion_status, ConversionStatus.NEEDS_HUMAN_REVIEW)
        self.assertIn("MULTIPLE_DOMAIN_MATCH", result.ambiguities)

    def test_unknown_scope_fails_before_resolution(self) -> None:
        with self.assertRaisesRegex(ValueError, "unknown domains"):
            self.framework.resolve("Submit an alpha request", domain_scope=("missing",))


class FailingProvider:
    def extract(self, text: str) -> ExtractedIntent:
        raise ProviderUnavailableError("offline")


class MalformedProvider:
    def extract(self, text: str) -> ExtractedIntent:
        return {"invalid": True}  # type: ignore[return-value]


class TypedProviderFailureTests(unittest.TestCase):
    def test_unavailable_provider_failure_is_retryable(self) -> None:
        result = IntentFrameworkBuilder().with_provider(FailingProvider()).add_domain_pack(
            pack("alpha", "alpha")
        ).build().resolve("Submit an alpha request")

        self.assertEqual(result.provider_failure.code, "PROVIDER_UNAVAILABLE")  # type: ignore[union-attr]
        self.assertTrue(result.provider_failure.retryable)  # type: ignore[union-attr]

    def test_malformed_output_has_typed_code(self) -> None:
        result = IntentFrameworkBuilder().with_provider(MalformedProvider()).add_domain_pack(
            pack("alpha", "alpha")
        ).build().resolve("Submit an alpha request")

        self.assertEqual(result.provider_failure.code, "MALFORMED_PROVIDER_OUTPUT")  # type: ignore[union-attr]


if __name__ == "__main__":
    unittest.main()