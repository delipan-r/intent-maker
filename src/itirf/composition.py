from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Any, Mapping

from itirf.domain import DomainPack
from itirf.contracts import _validate_client_identifier
from itirf.policy import DecisionPolicy
from itirf.ports import IntentProvider, ProviderRegistry
from itirf.ports.extensions import FeedbackSource, GrammarRewriter


def _freeze_json(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze_json(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze_json(item) for item in value)
    return value


def _thaw_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _thaw_json(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw_json(item) for item in value]
    return value


@dataclass(frozen=True)
class ComponentReference:
    identifier: str
    version: str

    def __post_init__(self) -> None:
        _validate_client_identifier(self.identifier, "component identifier")
        if not self.identifier.strip() or not self.version.strip():
            raise ValueError("component identifier and version are required")


@dataclass(frozen=True)
class FrameworkManifest:
    identifier: str
    client_identifier: str
    version: str
    contract_version: str
    provider_name: str
    domain_packs: tuple[ComponentReference, ...]
    policy: ComponentReference
    provider_configuration: Mapping[str, Any]
    content_digest: str

    def __post_init__(self) -> None:
        _validate_client_identifier(
            self.client_identifier, "manifest client_identifier"
        )
        if not all(
            value.strip()
            for value in (
                self.identifier,
                self.client_identifier,
                self.version,
                self.contract_version,
                self.provider_name,
                self.content_digest,
            )
        ):
            raise ValueError("framework manifest identity fields are required")
        if not self.domain_packs:
            raise ValueError("framework manifest requires at least one domain pack")
        identities = tuple(
            (reference.identifier.casefold(), reference.version)
            for reference in self.domain_packs
        )
        if len(set(identities)) != len(identities):
            raise ValueError("framework manifest contains duplicate domain packs")
        object.__setattr__(
            self,
            "provider_configuration",
            _freeze_json(dict(self.provider_configuration)),
        )


class DomainPackRegistry:
    def __init__(self) -> None:
        self._packs: dict[tuple[str, str], DomainPack] = {}

    def register(self, domain_pack: DomainPack) -> DomainPackRegistry:
        if not isinstance(domain_pack, DomainPack):
            raise TypeError("only validated DomainPack instances may be registered")
        key = (domain_pack.identifier.casefold(), domain_pack.version)
        if key in self._packs:
            raise ValueError(
                f"duplicate domain pack: {domain_pack.identifier}@{domain_pack.version}"
            )
        self._packs[key] = domain_pack
        return self

    def resolve(self, reference: ComponentReference) -> DomainPack:
        key = (reference.identifier.casefold(), reference.version)
        try:
            return self._packs[key]
        except KeyError as error:
            raise ValueError(
                f"unknown domain pack: {reference.identifier}@{reference.version}"
            ) from error


class PolicyRegistry:
    def __init__(self) -> None:
        self._policies: dict[tuple[str, str], DecisionPolicy] = {}

    def register(self, policy: DecisionPolicy) -> PolicyRegistry:
        key = (policy.identifier.casefold(), policy.version)
        if key in self._policies:
            raise ValueError(f"duplicate policy: {policy.identifier}@{policy.version}")
        self._policies[key] = policy
        return self

    def resolve(self, reference: ComponentReference) -> DecisionPolicy:
        key = (reference.identifier.casefold(), reference.version)
        try:
            return self._policies[key]
        except KeyError as error:
            raise ValueError(
                f"unknown policy: {reference.identifier}@{reference.version}"
            ) from error


@dataclass(frozen=True)
class RuntimeBundle:
    manifest: FrameworkManifest
    provider: IntentProvider
    domain_packs: tuple[DomainPack, ...]
    policy: DecisionPolicy
    configuration_digest: str
    feedback_source: FeedbackSource | None = None
    grammar_rewriter: GrammarRewriter | None = None

    def build_framework(self):
        from itirf.framework import IntentFrameworkBuilder

        builder = IntentFrameworkBuilder().with_provider(self.provider)
        for domain_pack in self.domain_packs:
            builder.add_domain_pack(domain_pack)
        configured = (
            builder.with_policy(self.policy)
            .with_client_identifier(self.manifest.client_identifier)
            .with_configuration_digest(self.configuration_digest)
        )
        if self.feedback_source is not None:
            configured.with_feedback_source(self.feedback_source)
        if self.grammar_rewriter is not None:
            configured.with_grammar_rewriter(self.grammar_rewriter)
        return configured.build()

    def with_feedback_source(self, feedback_source: FeedbackSource) -> RuntimeBundle:
        return replace(self, feedback_source=feedback_source)

    def with_grammar_rewriter(
        self, grammar_rewriter: GrammarRewriter
    ) -> RuntimeBundle:
        return replace(self, grammar_rewriter=grammar_rewriter)


def ontology_provider_configuration(
    domain_packs: tuple[DomainPack, ...],
) -> dict[str, Any]:
    actions = sorted(
        {journey.action for pack in domain_packs for journey in pack.journeys}
    )
    objects = sorted(
        {
            journey.business_object
            for pack in domain_packs
            for journey in pack.journeys
        }
    )
    domains = sorted(pack.identifier for pack in domain_packs)
    journeys = sorted(
        journey.identifier for pack in domain_packs for journey in pack.journeys
    )
    context: list[str] = []
    ontology: list[dict[str, Any]] = []
    for pack in sorted(domain_packs, key=lambda item: item.identifier):
        domain_context = [f"Domain {pack.identifier}: {pack.description}".strip()]
        context.extend(domain_context)
        for journey in sorted(pack.journeys, key=lambda item: item.identifier):
            examples = "; ".join(journey.examples)
            context.append(
                f"Journey {journey.identifier} means {journey.action} "
                f"{journey.business_object}: {journey.description}. "
                f"Examples: {examples}".strip()
            )
            domain_context.append(context[-1])
        for phrase, (action, _) in sorted(pack.action_aliases.items()):
            context.append(f"Action phrase {phrase!r} maps to {action!r}")
            domain_context.append(context[-1])
        for phrase, (business_object, _) in sorted(pack.object_aliases.items()):
            context.append(
                f"Object phrase {phrase!r} maps to {business_object!r}"
            )
            domain_context.append(context[-1])
        ontology.append(
            {
                "domain": pack.identifier,
                "description": pack.description,
                "journeys": tuple(
                    journey.identifier
                    for journey in sorted(pack.journeys, key=lambda item: item.identifier)
                ),
                "journey_signatures": tuple(
                    {
                        "journey": journey.identifier,
                        "action": journey.action,
                        "object": journey.business_object,
                    }
                    for journey in sorted(pack.journeys, key=lambda item: item.identifier)
                ),
                "actions": tuple(sorted({journey.action for journey in pack.journeys})),
                "objects": tuple(
                    sorted({journey.business_object for journey in pack.journeys})
                ),
                "context": " ".join(domain_context),
            }
        )
    return {
        "allowed_actions": tuple(actions),
        "allowed_objects": tuple(objects),
        "allowed_domains": tuple(domains),
        "allowed_journeys": tuple(journeys),
        "ontology_context": " ".join(context),
        "ontology": tuple(ontology),
    }


def compile_runtime_bundle(
    manifest: FrameworkManifest,
    provider_registry: ProviderRegistry,
    domain_registry: DomainPackRegistry,
    policy_registry: PolicyRegistry,
    **provider_overrides: Any,
) -> RuntimeBundle:
    domain_packs = tuple(
        domain_registry.resolve(reference) for reference in manifest.domain_packs
    )
    policy = policy_registry.resolve(manifest.policy)
    configuration = _thaw_json(manifest.provider_configuration)
    if manifest.provider_name == "mock-insurance":
        configuration = {
            **ontology_provider_configuration(domain_packs),
            **configuration,
        }
    configuration.update(provider_overrides)
    provider = provider_registry.create(manifest.provider_name, **configuration)
    capabilities = provider_registry.capabilities(manifest.provider_name)
    digest_source = {
        "client_identifier": manifest.client_identifier,
        "manifest": manifest.content_digest,
        "provider": f"{capabilities.name}@{capabilities.version}",
        "domain_packs": [
            f"{pack.identifier}@{pack.version}:{pack.content_digest}"
            for pack in domain_packs
        ],
        "policy": f"{policy.identifier}@{policy.version}:{policy.content_digest}",
    }
    configuration_digest = hashlib.sha256(
        json.dumps(
            digest_source, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("utf-8")
    ).hexdigest()
    return RuntimeBundle(
        manifest,
        provider,
        domain_packs,
        policy,
        configuration_digest,
    )


def override_runtime_provider(
    bundle: RuntimeBundle,
    provider_registry: ProviderRegistry,
    provider_name: str,
    **configuration: Any,
) -> RuntimeBundle:
    provider = provider_registry.create(provider_name, **configuration)
    capabilities = provider_registry.capabilities(provider_name)
    digest_source = {
        "base_configuration": bundle.configuration_digest,
        "provider": f"{capabilities.name}@{capabilities.version}",
        "provider_configuration": configuration,
    }
    configuration_digest = hashlib.sha256(
        json.dumps(
            digest_source, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("utf-8")
    ).hexdigest()
    return RuntimeBundle(
        bundle.manifest,
        provider,
        bundle.domain_packs,
        bundle.policy,
        configuration_digest,
        bundle.feedback_source,
        bundle.grammar_rewriter,
    )