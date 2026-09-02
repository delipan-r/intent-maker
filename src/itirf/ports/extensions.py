from typing import Any, Protocol

from itirf.contracts import (
    AmbiguityFinding,
    ExtractedIntent,
    IntentStep,
    RewriteCandidate,
    ResolutionCandidate,
    StructuredIntent,
    TextNormalizationResult,
)
from itirf.domain import DomainPack


class IntentNormalizer(Protocol):
    def normalize(self, value: str) -> TextNormalizationResult: ...


class GrammarRewriter(Protocol):
    def rewrite(self, value: str) -> RewriteCandidate | None: ...


class DomainRanker(Protocol):
    def rank(
        self, intent: ExtractedIntent, packs: tuple[DomainPack, ...]
    ) -> tuple[ResolutionCandidate, ...]: ...


class JourneyRanker(Protocol):
    def rank(
        self, intent: ExtractedIntent, pack: DomainPack | None
    ) -> tuple[ResolutionCandidate, ...]: ...


class ConfidenceStrategy(Protocol):
    def calculate(self, extraction: float, domain: float, journey: float) -> float: ...


class AmbiguityRule(Protocol):
    def evaluate(self, intent: ExtractedIntent) -> tuple[AmbiguityFinding, ...]: ...


class JourneyExpander(Protocol):
    def expand(
        self, journey_identifier: str | None, pack: DomainPack | None
    ) -> tuple[IntentStep, ...]: ...


class DomainLoader(Protocol):
    def load(self, source: str) -> DomainPack: ...


class FeedbackSource(Protocol):
    def adjustments(self, intent: ExtractedIntent) -> tuple["FeedbackAdjustment", ...]: ...


class DecisionSink(Protocol):
    def record(self, result: StructuredIntent) -> None: ...


class FeedbackSink(Protocol):
    def record_feedback(self, adjustment: "FeedbackAdjustment") -> None: ...


class ProviderFactory(Protocol):
    def __call__(self, **configuration: Any) -> "IntentProvider": ...


from itirf.ports.provider import IntentProvider
from itirf.feedback import FeedbackAdjustment