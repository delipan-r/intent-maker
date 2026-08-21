from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from time import sleep

from itirf.contracts import ExtractedIntent
from itirf.ports import IntentProvider, ProviderError, ProviderRateLimitError


@dataclass(frozen=True)
class RetryingIntentProvider:
    provider: IntentProvider
    max_attempts: int = 3
    initial_delay: float = 0.25
    backoff_multiplier: float = 2.0
    sleeper: Callable[[float], None] = sleep

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        if self.initial_delay < 0 or self.backoff_multiplier < 1:
            raise ValueError("retry delays are invalid")

    @property
    def capabilities(self):
        return self.provider.capabilities

    def extract(self, text: str) -> ExtractedIntent:
        delay = self.initial_delay
        for attempt in range(1, self.max_attempts + 1):
            try:
                return self.provider.extract(text)
            except ProviderError as error:
                if not error.retryable or attempt == self.max_attempts:
                    raise
                retry_after = (
                    error.retry_after
                    if isinstance(error, ProviderRateLimitError)
                    else None
                )
                self.sleeper(retry_after if retry_after is not None else delay)
                delay *= self.backoff_multiplier
        raise AssertionError("retry loop exhausted without returning or raising")