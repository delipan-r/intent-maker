from __future__ import annotations

from dataclasses import dataclass

from itirf.composition import RuntimeBundle
from itirf.contracts import (
    ClientPrincipal,
    ExtractedIntent,
    StructuredIntent,
    TextNormalizationResult,
    authorize_principal,
)


@dataclass(frozen=True)
class _ReplayProvider:
    extracted: ExtractedIntent
    capabilities: object
    name: str
    version: str

    def extract(self, text: str) -> ExtractedIntent:
        if text != self.extracted.source_text:
            raise ValueError("replay source text does not match stored extraction")
        return self.extracted


class _IdentityNormalizer:
    def normalize(self, value: str) -> TextNormalizationResult:
        return TextNormalizationResult(value, value)


def replay_extraction(
    bundle: RuntimeBundle,
    extracted: ExtractedIntent,
    principal: ClientPrincipal,
    domain_scope: tuple[str, ...] | None = None,
    language: str = "en",
) -> StructuredIntent:
    authorize_principal(
        principal,
        bundle.manifest.client_identifier,
        "resolver",
        "replayer",
    )
    capabilities = getattr(bundle.provider, "capabilities", None)
    if capabilities is None:
        raise ValueError("runtime provider capabilities are required for replay")
    provider = _ReplayProvider(
        extracted,
        capabilities,
        str(getattr(bundle.provider, "name", capabilities.name)),
        str(getattr(bundle.provider, "version", capabilities.version)),
    )
    from itirf.framework import IntentFrameworkBuilder

    builder = IntentFrameworkBuilder().with_provider(provider)
    for domain_pack in bundle.domain_packs:
        builder.add_domain_pack(domain_pack)
    framework = (
        builder.with_policy(bundle.policy)
        .with_normalizer(_IdentityNormalizer())
        .with_client_identifier(bundle.manifest.client_identifier)
        .with_configuration_digest(bundle.configuration_digest)
        .build()
    )
    return framework.resolve(
        extracted.source_text,
        domain_scope=domain_scope,
        language=language,
        principal=principal,
    )