import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from itirf.cli import load_deployment_bundle
from itirf import (
    ConversionStatus,
    DecisionTraceRecord,
    ProviderFailure,
    StructuredIntent,
)
from streamlit_app import (
    _authenticated_principal,
    _build_corrections,
    _development_mode,
    _load_hybrid_bundle,
    _provider_failure_message,
    _record_active_provider,
    _spelling_corrections,
)
from tests.test_cli import ROOT


class StreamlitAuthenticationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bundle = load_deployment_bundle(ROOT)

    @staticmethod
    def streamlit(token: str):
        return SimpleNamespace(
            context=SimpleNamespace(headers={"Authorization": f"Bearer {token}"})
        )

    def test_ai_semantic_bundle_is_primary_with_deterministic_fallback(self) -> None:
        bundle = _load_hybrid_bundle(str(ROOT), "fastino/gliner2-base-v1")

        self.assertEqual(bundle.provider.capabilities.name, "gliner2")
        self.assertEqual(
            bundle.challenger_bundle.provider.capabilities.name,  # type: ignore[union-attr]
            "mock-insurance",
        )

    @staticmethod
    def form_streamlit(token: str, submitted: bool = True):
        stopped = RuntimeError("streamlit stopped")
        errors = []
        return SimpleNamespace(
            context=SimpleNamespace(headers={}),
            session_state={},
            form=lambda _key: nullcontext(),
            subheader=lambda _label: None,
            caption=lambda _label: None,
            text_input=lambda _label, **_kwargs: token,
            form_submit_button=lambda _label, **_kwargs: submitted,
            error=errors.append,
            stop=lambda: (_ for _ in ()).throw(stopped),
            stopped=stopped,
            errors=errors,
        )

    def test_development_auth_requires_environment_subject_and_bearer(self) -> None:
        token = "development-token-that-is-at-least-32-characters"
        environment = {
            "ITIRF_AUTH_MODE": "development",
            "ITIRF_ENVIRONMENT": "development",
            "ITIRF_DEV_SUBJECT": "developer",
            "ITIRF_DEV_BEARER_TOKEN": token,
        }
        with patch.dict("os.environ", environment, clear=True):
            principal = _authenticated_principal(
                self.streamlit(token), self.bundle
            )
            self.assertEqual(principal.subject, "developer")
            with self.assertRaises(PermissionError):
                _authenticated_principal(self.streamlit("wrong-token"), self.bundle)

    def test_development_auth_is_forbidden_in_production(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "ITIRF_AUTH_MODE": "development",
                "ITIRF_ENVIRONMENT": "production",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(PermissionError, "forbidden"):
                _development_mode()

    def test_development_auth_accepts_direct_sign_in_and_remembers_session(self) -> None:
        token = "development-token-that-is-at-least-32-characters"
        streamlit = self.form_streamlit(f"  {token}  ")
        with patch.dict(
            "os.environ",
            {
                "ITIRF_AUTH_MODE": "development",
                "ITIRF_ENVIRONMENT": "development",
                "ITIRF_DEV_SUBJECT": "developer",
                "ITIRF_DEV_BEARER_TOKEN": token,
            },
            clear=True,
        ):
            principal = _authenticated_principal(streamlit, self.bundle)
            streamlit.text_input = lambda _label, **_kwargs: ""
            remembered = _authenticated_principal(streamlit, self.bundle)
        self.assertEqual(principal.subject, "developer")
        self.assertEqual(remembered, principal)

    def test_development_auth_rejects_invalid_direct_sign_in(self) -> None:
        streamlit = self.form_streamlit("wrong-token")
        with patch.dict(
            "os.environ",
            {
                "ITIRF_AUTH_MODE": "development",
                "ITIRF_ENVIRONMENT": "development",
                "ITIRF_DEV_SUBJECT": "developer",
                "ITIRF_DEV_BEARER_TOKEN": "development-token-that-is-at-least-32-characters",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "streamlit stopped"):
                _authenticated_principal(streamlit, self.bundle)
        self.assertEqual(
            streamlit.errors,
            ["Development bearer authentication failed"],
        )

    def test_provider_change_clears_result_and_review_state(self) -> None:
        streamlit = SimpleNamespace(
            session_state={
                "_itirf_active_provider": "Deterministic only",
                "result": object(),
                "case": object(),
            }
        )

        _record_active_provider(streamlit, "AI semantic mapping")

        self.assertEqual(
            streamlit.session_state,
            {"_itirf_active_provider": "AI semantic mapping"},
        )

    def test_spelling_corrections_are_read_from_trace(self) -> None:
        result = StructuredIntent(
            "Verify cleiam is created",
            ConversionStatus.NEEDS_HUMAN_REVIEW,
            False,
            True,
            None,
            None,
            trace=(
                DecisionTraceRecord(
                    1,
                    "spelling_normalization",
                    "CORRECTED",
                    ("cleiam->claim:distance=2",),
                ),
            ),
        )

        self.assertEqual(_spelling_corrections(result), ("cleiam->claim",))

    def test_provider_failure_message_exposes_reason_and_retryability(self) -> None:
        result = StructuredIntent(
            "Create customer",
            ConversionStatus.PROVIDER_FAILURE,
            False,
            False,
            None,
            None,
            provider_failure=ProviderFailure(
                "PROVIDER_UNAVAILABLE", "model failed to load", True
            ),
        )

        self.assertEqual(
            _provider_failure_message(result),
            "PROVIDER_UNAVAILABLE: model failed to load (Retryable)",
        )

    def test_build_corrections_omits_unchanged_and_blank_values(self) -> None:
        result = StructuredIntent(
            "Submit a claim",
            ConversionStatus.NEEDS_HUMAN_REVIEW,
            False,
            True,
            "insurance",
            "claim_submission",
        )
        corrections = _build_corrections(
            result,
            {
                "source_text": " Submit a claim ",
                "domain": "insurance",
                "journey": "claim_submission",
                "business_action": "  ",
                "business_object": "",
                "expected_outcome": " ",
            },
        )
        self.assertEqual(corrections, ())

    def test_build_corrections_supports_all_fields_in_stable_order(self) -> None:
        result = StructuredIntent(
            "Submit a claim",
            ConversionStatus.NEEDS_HUMAN_REVIEW,
            False,
            True,
            "insurance",
            "claim_submission",
        )
        corrections = _build_corrections(
            result,
            {
                "expected_outcome": " Claim is accepted ",
                "business_object": " policy claim ",
                "business_action": " file ",
                "journey": "claim_update",
                "domain": "claims",
                "source_text": " File policy claim ",
            },
        )
        self.assertEqual(
            tuple(correction.field for correction in corrections),
            (
                "source_text",
                "domain",
                "journey",
                "business_action",
                "business_object",
                "expected_outcome",
            ),
        )
        self.assertEqual(corrections[0].original_value, "Submit a claim")
        self.assertEqual(corrections[1].original_value, "insurance")
        self.assertEqual(corrections[2].original_value, "claim_submission")
        self.assertEqual(corrections[3].original_value, None)
        self.assertEqual(corrections[-1].corrected_value, "Claim is accepted")


if __name__ == "__main__":
    unittest.main()