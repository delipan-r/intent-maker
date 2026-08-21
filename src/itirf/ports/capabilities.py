from dataclasses import dataclass

from itirf.contracts import IntentMode


@dataclass(frozen=True)
class ProviderCapabilities:
    name: str
    version: str
    supported_modes: frozenset[IntentMode]
    supported_languages: frozenset[str] = frozenset({"en"})
    confidence_semantics: str = "calibrated_probability"
    structured_output: bool = True
    required_configuration: tuple[str, ...] = ()
    minimum_contract_version: str = "1.5.0"
    maximum_contract_version: str = "1.999.999"

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.version.strip():
            raise ValueError("provider capability name and version are required")
        if not self.supported_modes:
            raise ValueError("provider must support at least one intent mode")
        if not self.supported_languages:
            raise ValueError("provider must support at least one language")
        if not self.confidence_semantics.strip():
            raise ValueError("provider confidence semantics are required")