from __future__ import annotations

from dataclasses import dataclass

from itirf.contracts import (
    ClientPrincipal,
    ResolutionContext,
    ResolutionRequest,
    StructuredIntent,
    authorize_principal,
)
from itirf.domain import DomainPack
from itirf.pipeline import CONTRACT_VERSION, IntentPipeline
from itirf.policy import DecisionPolicy
from itirf.ports import IntentProvider, ProviderCompatibilityError, ProviderRegistry
from itirf.ports.extensions import FeedbackSource, GrammarRewriter, IntentNormalizer
from itirf.observability import EventSink, ObservabilityEvent


def _version_tuple(value: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in value.split("."))
    except ValueError as error:
        raise ProviderCompatibilityError(f"invalid compatibility version: {value}") from error


@dataclass(frozen=True)
class IntentFramework:
    _pipeline: IntentPipeline
    _client_identifier: str = ""
    _event_sink: EventSink | None = None
    _max_input_length: int = 100_000

    def resolve(
        self,
        text: str,
        domain_scope: tuple[str, ...] | None = None,
        language: str = "en",
        principal: ClientPrincipal | None = None,
    ) -> StructuredIntent:
        return self.resolve_request(
            ResolutionRequest(
                source_text=text,
                domain_scope=domain_scope,
                language=language,
                context=ResolutionContext(client_identifier=self._client_identifier),
            ),
            principal,
        )

    def resolve_request(
        self,
        request: ResolutionRequest,
        principal: ClientPrincipal | None = None,
    ) -> StructuredIntent:
        if self._client_identifier:
            if principal is None:
                raise PermissionError("verified client principal is required")
            authorize_principal(principal, self._client_identifier, "resolver")
            if request.context.client_identifier != self._client_identifier:
                raise PermissionError("request client does not match framework binding")
        if len(request.source_text) > self._max_input_length:
            raise ValueError(
                f"intent text exceeds maximum length {self._max_input_length}"
            )
        attributes = tuple(
            (key, value)
            for key, value in (
                ("request_id", request.context.request_id),
                ("correlation_id", request.context.correlation_id),
                ("client_identifier", request.context.client_identifier),
            )
            if value
        )
        if self._event_sink:
            self._event_sink.emit(ObservabilityEvent("resolution.started", attributes))
        try:
            result = self._pipeline.run(
                request.source_text,
                domain_scope=request.domain_scope,
                language=request.language,
            )
        except Exception as error:
            if self._event_sink:
                self._event_sink.emit(
                    ObservabilityEvent(
                        "resolution.failed",
                        attributes + (("error_type", type(error).__name__),),
                    )
                )
            raise
        if self._event_sink:
            self._event_sink.emit(
                ObservabilityEvent(
                    "resolution.completed",
                    attributes + (("status", result.conversion_status.value),),
                )
            )
        return result


class IntentFrameworkBuilder:
    def __init__(self) -> None:
        self._provider: IntentProvider | None = None
        self._provider_registry: ProviderRegistry | None = None
        self._domain_packs: dict[str, DomainPack] = {}
        self._policy = DecisionPolicy()
        self._feedback_source: FeedbackSource | None = None
        self._client_identifier = ""
        self._configuration_digest = ""
        self._event_sink: EventSink | None = None
        self._max_input_length = 100_000
        self._normalizer: IntentNormalizer | None = None
        self._grammar_rewriter: GrammarRewriter | None = None

    def with_provider(self, provider: IntentProvider) -> IntentFrameworkBuilder:
        self._provider = provider
        return self

    def with_provider_registry(
        self, registry: ProviderRegistry
    ) -> IntentFrameworkBuilder:
        self._provider_registry = registry
        return self

    def with_provider_name(
        self, name: str, **configuration: object
    ) -> IntentFrameworkBuilder:
        if self._provider_registry is None:
            raise ValueError("a provider registry must be configured first")
        self._provider = self._provider_registry.create(name, **configuration)
        return self

    def add_domain_pack(self, domain_pack: DomainPack) -> IntentFrameworkBuilder:
        if domain_pack.identifier in self._domain_packs:
            raise ValueError(f"duplicate domain pack: {domain_pack.identifier}")
        self._domain_packs[domain_pack.identifier] = domain_pack
        return self

    def with_policy(self, policy: DecisionPolicy) -> IntentFrameworkBuilder:
        self._policy = policy
        return self

    def with_feedback_source(
        self, feedback_source: FeedbackSource
    ) -> IntentFrameworkBuilder:
        self._feedback_source = feedback_source
        return self

    def with_normalizer(
        self, normalizer: IntentNormalizer
    ) -> IntentFrameworkBuilder:
        self._normalizer = normalizer
        return self

    def with_grammar_rewriter(
        self, grammar_rewriter: GrammarRewriter
    ) -> IntentFrameworkBuilder:
        self._grammar_rewriter = grammar_rewriter
        return self

    def with_configuration_digest(self, digest: str) -> IntentFrameworkBuilder:
        if digest and (len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest)):
            raise ValueError("configuration digest must be a lowercase SHA-256 digest")
        self._configuration_digest = digest
        return self

    def with_client_identifier(self, client_identifier: str) -> IntentFrameworkBuilder:
        if not client_identifier.strip():
            raise ValueError("client identifier is required")
        self._client_identifier = client_identifier
        return self

    def with_event_sink(self, event_sink: EventSink) -> IntentFrameworkBuilder:
        self._event_sink = event_sink
        return self

    def with_max_input_length(self, maximum: int) -> IntentFrameworkBuilder:
        if maximum < 1:
            raise ValueError("maximum input length must be positive")
        self._max_input_length = maximum
        return self

    def build(self) -> IntentFramework:
        if self._provider is None:
            raise ValueError("an extraction provider is required")
        if not self._domain_packs:
            raise ValueError("at least one domain pack is required")
        if self._client_identifier and self._event_sink is not None:
            sink_client = getattr(self._event_sink, "client_identifier", None)
            if sink_client != self._client_identifier:
                raise ValueError("bound framework requires a matching client event sink")
        capabilities = getattr(self._provider, "capabilities", None)
        if capabilities is not None:
            current = _version_tuple(CONTRACT_VERSION)
            minimum = _version_tuple(capabilities.minimum_contract_version)
            maximum = _version_tuple(capabilities.maximum_contract_version)
            if not minimum <= current <= maximum:
                raise ProviderCompatibilityError(
                    f"provider {capabilities.name!r} does not support contract {CONTRACT_VERSION}"
                )
            if not capabilities.structured_output:
                raise ProviderCompatibilityError(
                    f"provider {capabilities.name!r} must support structured output"
                )
        return IntentFramework(
            _pipeline=IntentPipeline(
                self._provider,
                domain_packs=tuple(self._domain_packs.values()),
                policy=self._policy,
                feedback_source=self._feedback_source,
                client_identifier=self._client_identifier,
                configuration_digest=self._configuration_digest,
                normalizer=self._normalizer,
                grammar_rewriter=self._grammar_rewriter,
            ),
            _client_identifier=self._client_identifier,
            _event_sink=self._event_sink,
            _max_input_length=self._max_input_length,
        )
