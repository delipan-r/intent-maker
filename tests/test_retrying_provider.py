import unittest

from itirf import ExtractedIntent, IntentMode
from itirf.adapters import RetryingIntentProvider
from itirf.ports import (
    MalformedProviderOutputError,
    ProviderCapabilities,
    ProviderRateLimitError,
    ProviderUnavailableError,
)


class SequenceProvider:
    capabilities = ProviderCapabilities(
        "sequence", "1.0.0", frozenset(IntentMode)
    )

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def extract(self, text):
        outcome = self.outcomes[self.calls]
        self.calls += 1
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class RetryingProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.intent = ExtractedIntent(
            "text", IntentMode.HIGH_LEVEL_JOURNEY, "submit", "claim", confidence=0.9
        )

    def test_retries_retryable_errors_with_backoff(self) -> None:
        provider = SequenceProvider(
            [ProviderUnavailableError("down"), ProviderUnavailableError("down"), self.intent]
        )
        delays = []

        result = RetryingIntentProvider(
            provider, initial_delay=0.5, sleeper=delays.append
        ).extract("text")

        self.assertEqual(result, self.intent)
        self.assertEqual(delays, [0.5, 1.0])
        self.assertEqual(provider.calls, 3)

    def test_honors_retry_after(self) -> None:
        provider = SequenceProvider([ProviderRateLimitError("slow", 2.5), self.intent])
        delays = []

        RetryingIntentProvider(provider, sleeper=delays.append).extract("text")

        self.assertEqual(delays, [2.5])

    def test_does_not_retry_non_retryable_errors(self) -> None:
        provider = SequenceProvider([MalformedProviderOutputError("bad")])

        with self.assertRaises(MalformedProviderOutputError):
            RetryingIntentProvider(provider, sleeper=lambda _: None).extract("text")

        self.assertEqual(provider.calls, 1)


if __name__ == "__main__":
    unittest.main()