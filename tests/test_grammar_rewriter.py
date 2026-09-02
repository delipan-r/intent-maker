import unittest

from itirf.adapters.grammar_rewriter import LocalTransformersGrammarRewriter


class LocalTransformersGrammarRewriterTests(unittest.TestCase):
    def test_generates_deterministic_rewrite(self) -> None:
        calls = []

        def generator(prompt, **configuration):
            calls.append((prompt, configuration))
            return [{"generated_text": "Verify that the claim is created."}]

        rewriter = LocalTransformersGrammarRewriter(
            "local/grammar", "abc123", generator=generator
        )

        candidate = rewriter.rewrite("Verify claim is created")

        self.assertEqual(candidate.text, "Verify that the claim is created.")  # type: ignore[union-attr]
        self.assertEqual(candidate.model, "local/grammar@abc123")  # type: ignore[union-attr]
        self.assertFalse(calls[0][1]["do_sample"])
        self.assertEqual(calls[0][1]["num_beams"], 1)

    def test_unchanged_output_returns_no_candidate(self) -> None:
        rewriter = LocalTransformersGrammarRewriter(
            "local/grammar",
            "abc123",
            generator=lambda _prompt, **_configuration: [
                {"generated_text": "Verify claim is created"}
            ],
        )

        self.assertIsNone(rewriter.rewrite("Verify claim is created"))

    def test_rejects_malformed_output(self) -> None:
        rewriter = LocalTransformersGrammarRewriter(
            "local/grammar",
            "abc123",
            generator=lambda _prompt, **_configuration: [],
        )

        with self.assertRaisesRegex(ValueError, "malformed"):
            rewriter.rewrite("Verify claim is created")


if __name__ == "__main__":
    unittest.main()