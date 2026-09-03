import importlib.util
import os
import unittest

from itirf.adapters import GLiNER2Provider, OllamaJsonProvider, OpenAIJsonProvider
from itirf.contracts import ExtractedIntent


LIVE_ENABLED = os.getenv("ITIRF_RUN_LIVE_TESTS") == "1"
LIVE_PROVIDERS = frozenset(
    provider.strip().casefold()
    for provider in os.getenv(
        "ITIRF_LIVE_PROVIDERS", "openai,ollama,gliner2"
    ).split(",")
    if provider.strip()
)


def require_live_provider(name: str):
    def decorate(test: object) -> object:
        return unittest.skipUnless(
            LIVE_ENABLED and name in LIVE_PROVIDERS,
            f"set ITIRF_RUN_LIVE_TESTS=1 and select {name!r} in "
            "ITIRF_LIVE_PROVIDERS",
        )(test)

    return decorate


class LiveProviderIntegrationTests(unittest.TestCase):
    def assert_valid_intent(self, result: ExtractedIntent) -> None:
        self.assertIsInstance(result, ExtractedIntent)
        self.assertGreaterEqual(result.confidence, 0.0)
        self.assertLessEqual(result.confidence, 1.0)
        self.assertTrue(result.business_action or result.business_object)

    @require_live_provider("openai")
    @unittest.skipUnless(
        os.getenv("OPENAI_API_KEY"),
        "OPENAI_API_KEY is required for the live OpenAI test",
    )
    def test_openai_actual_api(self) -> None:
        provider = OpenAIJsonProvider(
            api_key=os.environ["OPENAI_API_KEY"],
            model=os.getenv("ITIRF_OPENAI_MODEL", "gpt-4.1-mini"),
            base_url=os.getenv("ITIRF_OPENAI_BASE_URL", "https://api.openai.com/v1"),
        )

        self.assert_valid_intent(provider.extract("Book a flight"))

    @require_live_provider("ollama")
    def test_ollama_actual_server_and_model(self) -> None:
        provider = OllamaJsonProvider(
            model=os.getenv("ITIRF_OLLAMA_MODEL", "llama3.2"),
            base_url=os.getenv("ITIRF_OLLAMA_BASE_URL", "http://localhost:11434"),
        )

        self.assert_valid_intent(provider.extract("Book a hotel"))

    @require_live_provider("gliner2")
    @unittest.skipUnless(
        importlib.util.find_spec("gliner2") is not None,
        "install gliner2 to validate its actual runtime and model API",
    )
    def test_gliner2_installed_runtime_and_model_api(self) -> None:
        provider = GLiNER2Provider(
            model_name=os.getenv(
                "ITIRF_GLINER2_MODEL", "fastino/gliner2-base-v1"
            )
        )

        result = provider.extract("Onboard an employee")

        self.assert_valid_intent(result)
        self.assertEqual(result.business_action.lower(), "onboard")  # type: ignore[union-attr]
        self.assertEqual(result.business_object.lower(), "employee")  # type: ignore[union-attr]


if __name__ == "__main__":
    unittest.main()