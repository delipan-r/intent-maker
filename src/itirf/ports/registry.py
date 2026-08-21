from typing import Any, Protocol

from itirf.ports.capabilities import ProviderCapabilities
from itirf.ports.provider import IntentProvider


class ProviderRegistry(Protocol):
    def create(self, name: str, **configuration: Any) -> IntentProvider: ...

    def capabilities(self, name: str) -> ProviderCapabilities: ...

    def available(self) -> tuple[str, ...]: ...