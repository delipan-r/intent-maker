import os
import unittest

from itirf.adapters.grammar_rewriter import LocalTransformersGrammarRewriter


LIVE_ENABLED = os.getenv("ITIRF_RUN_GRAMMAR_MODEL_TEST") == "1"


@unittest.skipUnless(
    LIVE_ENABLED,
    "set ITIRF_RUN_GRAMMAR_MODEL_TEST=1 to load a real transformer model",
)
class LiveGrammarRewriterIntegrationTests(unittest.TestCase):
    def test_real_model_loads_from_local_cache_and_generates(self) -> None:
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        model_name = os.getenv(
            "ITIRF_GRAMMAR_MODEL", "hf-internal-testing/tiny-random-t5"
        )
        revision = os.getenv("ITIRF_GRAMMAR_MODEL_REVISION", "main")
        allow_download = os.getenv("ITIRF_ALLOW_MODEL_DOWNLOAD") == "1"
        AutoTokenizer.from_pretrained(
            model_name,
            revision=revision,
            local_files_only=not allow_download,
        )
        AutoModelForSeq2SeqLM.from_pretrained(
            model_name,
            revision=revision,
            local_files_only=not allow_download,
        )
        rewriter = LocalTransformersGrammarRewriter(
            model_name,
            revision,
            maximum_tokens=8,
        )

        result = rewriter.rewrite("Verify claim is created")

        self.assertEqual(rewriter.model_identifier, f"{model_name}@{revision}")
        if result is not None:
            self.assertTrue(result.text.strip())


if __name__ == "__main__":
    unittest.main()