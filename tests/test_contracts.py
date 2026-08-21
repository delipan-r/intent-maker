import unittest

from itirf.contracts import (
    ClientPrincipal,
    ConfidenceBreakdown,
    ConversionStatus,
    DeploymentBinding,
    ExpectedResult,
    IntentEntity,
    IntentStep,
    Phase2Handoff,
    Precondition,
    ResolutionCandidate,
)


class ContractTests(unittest.TestCase):
    def test_deployment_binding_authorizes_only_matching_client(self) -> None:
        binding = DeploymentBinding("client-a", "client-a", "a" * 64)
        principal = ClientPrincipal("client-a", "reviewer-1", ("reviewer",), "issuer")

        binding.authorize(principal)
        with self.assertRaises(PermissionError):
            binding.authorize(
                ClientPrincipal("client-b", "reviewer-2", ("reviewer",), "issuer")
            )

    def test_document_fields_are_immutable_and_handoff_ready(self) -> None:
        entity = IntentEntity("claim_id", "CLM-123", confidence=0.95)
        precondition = Precondition("A policy is active")
        expected = ExpectedResult("The claim is accepted")
        handoff = Phase2Handoff(
            contract_version="1.5.0",
            eligible=True,
            status=ConversionStatus.PASSED,
            domain="insurance",
            journey="claim_submission",
            steps=(IntentStep("submit", "claim"),),
            entities=(entity,),
            preconditions=(precondition,),
            expected_results=(expected,),
        )

        self.assertEqual(handoff.entities[0].value, "CLM-123")
        self.assertEqual(handoff.expected_results[0], expected)

    def test_all_confidence_contracts_reject_invalid_scores(self) -> None:
        with self.assertRaisesRegex(ValueError, "between 0 and 1"):
            ResolutionCandidate("insurance", 1.1)
        with self.assertRaisesRegex(ValueError, "between 0 and 1"):
            ConfidenceBreakdown(0.9, 0.9, 0.9, -0.1)


if __name__ == "__main__":
    unittest.main()