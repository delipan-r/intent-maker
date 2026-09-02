import json
import unittest
from pathlib import Path
from typing import Any, Mapping
from unittest.mock import patch

from itirf.adapters import (
    GLiNER2Provider,
    OllamaJsonProvider,
    OpenAIJsonProvider,
    RecordedFixtureProvider,
)
from itirf.adapters.gliner2_provider import _GLiNER2Extractor
from itirf.conformance import ProviderConformanceCase, run_provider_conformance
from itirf.contracts import IntentMode
from itirf.ports import MalformedProviderOutputError
from itirf.ports import MalformedProviderOutputError
from itirf.providers import MockInsuranceProvider
from itirf import load_domain_pack, ontology_provider_configuration


ROOT = Path(__file__).resolve().parents[1]


class FakeTransport:
    def __init__(self, payload: object) -> None:
        self.payload = payload
        self.requests: list[Mapping[str, Any]] = []

    def post_json(
        self,
        url: str,
        headers: Mapping[str, str],
        payload: Mapping[str, Any],
        timeout: float,
    ) -> Mapping[str, Any]:
        self.requests.append(payload)
        return {
            "choices": [
                {"message": {"content": json.dumps(self.payload)}}
            ]
        }


class FakeOllamaTransport(FakeTransport):
    def post_json(
        self,
        url: str,
        headers: Mapping[str, str],
        payload: Mapping[str, Any],
        timeout: float,
    ) -> Mapping[str, Any]:
        self.requests.append(payload)
        return {"message": {"content": json.dumps(self.payload)}}


class FakeStructuredExtractor:
    def __init__(self, payload: Mapping[str, Any]) -> None:
        self.payload = payload
        self.schemas: list[Mapping[str, Any]] = []

    def extract(self, text: str, schema: Mapping[str, Any]) -> Mapping[str, Any]:
        self.schemas.append(schema)
        return self.payload


class DocumentedGLiNER2Model:
    def extract_json(
        self,
        text: str,
        schema: Mapping[str, Any],
        include_confidence: bool = False,
    ) -> Mapping[str, Any]:
        return {
            "intent": [
                {
                    "intent_mode": {
                        "text": "HIGH_LEVEL_JOURNEY",
                        "confidence": 0.92,
                    },
                    "business_action": {"text": "book", "confidence": 0.9},
                    "business_object": {"text": "flight", "confidence": 0.88},
                }
            ]
        }


class DocumentedGLiNER2Runtime:
    @classmethod
    def from_pretrained(cls, model_name: str) -> DocumentedGLiNER2Model:
        return DocumentedGLiNER2Model()


class ProviderConformanceTests(unittest.TestCase):
    def test_mock_provider_passes_conformance(self) -> None:
        results = run_provider_conformance(
            MockInsuranceProvider(),
            (
                ProviderConformanceCase(
                    "Submit an insurance claim", IntentMode.HIGH_LEVEL_JOURNEY
                ),
            ),
        )

        self.assertEqual(results[0].business_action, "submit")

    def test_mock_provider_uses_configured_customer_ontology(self) -> None:
        pack = load_domain_pack(ROOT / "domains" / "customer-management")
        provider = MockInsuranceProvider(**ontology_provider_configuration((pack,)))

        result = provider.extract(
            "Please make sure that the customer account gets created successfully"
        )

        self.assertEqual(result.business_action, "create")
        self.assertEqual(result.business_object, "customer")
        self.assertEqual(result.proposed_domain, "customer-management")

    def test_mock_provider_disambiguates_configured_journey_signatures(self) -> None:
        packs = tuple(
            load_domain_pack(ROOT / "domains" / identifier)
            for identifier in ("hr", "travel")
        )
        provider = MockInsuranceProvider(**ontology_provider_configuration(packs))

        booking = provider.extract("Cancel my booking")
        leave = provider.extract("Submit employee leave")

        self.assertEqual(
            (booking.business_action, booking.business_object, booking.proposed_domain),
            ("cancel", "booking", "travel"),
        )
        self.assertEqual(
            (leave.business_action, leave.business_object, leave.proposed_domain),
            ("submit", "leave", "hr"),
        )

    def test_recorded_provider_replays_all_modes_deterministically(self) -> None:
        provider = RecordedFixtureProvider.from_json(
            ROOT / "tests" / "fixtures" / "recorded_provider.json"
        )
        cases = (
            ProviderConformanceCase(
                "Submit an insurance claim", IntentMode.HIGH_LEVEL_JOURNEY
            ),
            ProviderConformanceCase(
                "Open the claim and enter details", IntentMode.DETAILED_PROCEDURAL
            ),
        )

        first = run_provider_conformance(provider, cases)
        second = run_provider_conformance(provider, cases)

        self.assertEqual(first, second)
        self.assertEqual(first[0].entities[0].name, "claim_id")

    def test_openai_json_provider_passes_same_conformance(self) -> None:
        transport = FakeTransport(
            {
                "intent_mode": "HIGH_LEVEL_JOURNEY",
                "business_action": "book",
                "business_object": "flight",
                "confidence": 0.94,
            }
        )
        provider = OpenAIJsonProvider("test-key", transport=transport)

        result = run_provider_conformance(
            provider,
            (
                ProviderConformanceCase(
                    "Book a flight", IntentMode.HIGH_LEVEL_JOURNEY
                ),
            ),
        )[0]

        self.assertEqual(result.business_object, "flight")
        self.assertEqual(transport.requests[0]["temperature"], 0)

    def test_openai_malformed_content_is_typed(self) -> None:
        provider = OpenAIJsonProvider(
            "test-key", transport=FakeTransport({"business_action": "book"})
        )

        with self.assertRaises(MalformedProviderOutputError):
            provider.extract("Book a flight")

    def test_ollama_json_provider_passes_same_conformance(self) -> None:
        transport = FakeOllamaTransport(
            {
                "intent_mode": "HIGH_LEVEL_JOURNEY",
                "business_action": "book",
                "business_object": "hotel",
                "confidence": 0.93,
            }
        )
        provider = OllamaJsonProvider(transport=transport)

        result = run_provider_conformance(
            provider,
            (ProviderConformanceCase("Book a hotel", IntentMode.HIGH_LEVEL_JOURNEY),),
        )[0]

        self.assertEqual(result.business_object, "hotel")
        self.assertEqual(transport.requests[0]["format"], "json")

    def test_gliner2_provider_passes_same_conformance(self) -> None:
        extractor = FakeStructuredExtractor(
            {
                "intent_mode": "HIGH_LEVEL_JOURNEY",
                "business_action": "onboard",
                "business_object": "employee",
                "confidence": 0.91,
            }
        )
        provider = GLiNER2Provider(extractor=extractor)

        result = run_provider_conformance(
            provider,
            (
                ProviderConformanceCase(
                    "Onboard an employee", IntentMode.HIGH_LEVEL_JOURNEY
                ),
            ),
        )[0]

        self.assertEqual(result.business_action, "onboard")
        self.assertIn("intent", extractor.schemas[0])

    def test_gliner2_documented_runtime_response_is_adapted(self) -> None:
        with patch(
            "itirf.adapters.gliner2_provider.import_module",
            return_value=type("Runtime", (), {"GLiNER2": DocumentedGLiNER2Runtime}),
        ):
            extractor = _GLiNER2Extractor("fastino/gliner2-base-v1")

        payload = extractor.extract("Book a flight", GLiNER2Provider._schema)

        self.assertEqual(payload["intent_mode"], "HIGH_LEVEL_JOURNEY")
        self.assertEqual(payload["business_action"], "book")
        self.assertEqual(payload["business_object"], "flight")
        self.assertEqual(payload["confidence"], 0.88)

    def test_gliner2_model_loading_is_deferred_until_extraction(self) -> None:
        with patch("itirf.adapters.gliner2_provider._GLiNER2Extractor") as extractor:
            extractor.return_value.extract.return_value = {
                "intent_mode": "HIGH_LEVEL_JOURNEY",
                "business_action": "onboard",
                "business_object": "employee",
                "confidence": 0.9,
            }
            provider = GLiNER2Provider("fastino/gliner2-base-v1")
            extractor.assert_not_called()

            provider.extract("Onboard an employee")

            extractor.assert_called_once_with("fastino/gliner2-base-v1")

    def test_gliner2_schema_is_constrained_by_private_ontology(self) -> None:
        extractor = FakeStructuredExtractor(
            {
                "intent_mode": "HIGH_LEVEL_JOURNEY",
                "proposed_domain": "insurance",
                "proposed_journey": "claim_submission",
                "business_action": "submit",
                "business_object": "claim",
                "confidence": 0.9,
            }
        )
        provider = GLiNER2Provider(
            extractor=extractor,
            allowed_actions=("submit", "update", "cancel"),
            allowed_objects=("claim",),
            allowed_domains=("insurance",),
            allowed_journeys=("claim_submission", "claim_update"),
            ontology_context="Lodge means submit. Reimbursement request means claim.",
        )

        result = provider.extract("Lodge a request for reimbursement")

        fields = extractor.schemas[0]["intent"]
        fields_by_name = {field.split("::", 1)[0]: field for field in fields}
        self.assertIn(
            "business_action::[submit|update|cancel]",
            fields_by_name["business_action"],
        )
        self.assertIn(
            "business_object::[claim]", fields_by_name["business_object"]
        )
        self.assertIn(
            "proposed_domain::[insurance]", fields_by_name["proposed_domain"]
        )
        self.assertIn(
            "proposed_journey::[claim_submission|claim_update]",
            fields_by_name["proposed_journey"],
        )
        self.assertIn("Reimbursement request", fields_by_name["proposed_journey"])
        self.assertEqual(result.proposed_domain, "insurance")
        self.assertEqual(result.proposed_journey, "claim_submission")
        self.assertEqual(result.business_action, "submit")
        self.assertEqual(result.business_object, "claim")

    def test_gliner2_rejects_out_of_ontology_values(self) -> None:
        provider = GLiNER2Provider(
            extractor=FakeStructuredExtractor(
                {
                    "intent_mode": "HIGH_LEVEL_JOURNEY",
                    "business_action": "lodge",
                    "business_object": "reimbursement request",
                    "confidence": 0.9,
                }
            ),
            allowed_actions=("submit",),
            allowed_objects=("claim",),
        )

        with self.assertRaisesRegex(
            MalformedProviderOutputError, "out-of-ontology business_action"
        ):
            provider.extract("Lodge a request for reimbursement")


if __name__ == "__main__":
    unittest.main()