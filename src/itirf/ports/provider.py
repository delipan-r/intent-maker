from typing import Protocol

from itirf.contracts import ExtractedIntent
from itirf.ports.capabilities import ProviderCapabilities


class IntentProvider(Protocol):
    @property
    def capabilities(self) -> ProviderCapabilities: ...

    def extract(self, text: str) -> ExtractedIntent: ...