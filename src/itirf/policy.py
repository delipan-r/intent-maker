from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping

from itirf.contracts import ConversionStatus


@dataclass(frozen=True)
class PolicyDecision:
    status: ConversionStatus
    warnings: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class DecisionPolicy:
    identifier: str = "default"
    version: str = "1.0.0"
    confidence_strategy: str = "weighted_components"
    extraction_weight: float = 0.40
    domain_weight: float = 0.30
    journey_weight: float = 0.30
    review_threshold: float = 0.80
    pass_threshold: float = 0.90
    extraction_floor: float = 0.70
    domain_floor: float = 0.70
    journey_floor: float = 0.70
    domain_candidate_margin: float = 0.05
    suggestion_limit: int = 3
    suggestion_floor: float = 0.60
    content_digest: str = ""
    ambiguity_severities: Mapping[str, str] = field(default_factory=dict)
    require_detailed_steps: bool = True
    require_mixed_steps: bool = True
    feedback_min_adjustment: float = -0.10
    feedback_max_adjustment: float = 0.10

    def __post_init__(self) -> None:
        weights = (
            self.extraction_weight,
            self.domain_weight,
            self.journey_weight,
        )
        if abs(sum(weights) - 1.0) > 1e-9:
            raise ValueError("confidence weights must total 1.0")
        if any(weight < 0.0 for weight in weights):
            raise ValueError("confidence weights must not be negative")
        if not 0.0 <= self.review_threshold <= self.pass_threshold <= 1.0:
            raise ValueError("confidence thresholds are invalid")
        component_values = (
            self.extraction_floor,
            self.domain_floor,
            self.journey_floor,
            self.domain_candidate_margin,
        )
        if any(not 0.0 <= value <= 1.0 for value in component_values):
            raise ValueError("confidence floors and candidate margin must be in [0,1]")
        if self.suggestion_limit < 1:
            raise ValueError("suggestion_limit must be positive")
        if not 0.0 <= self.suggestion_floor <= 1.0:
            raise ValueError("suggestion_floor must be between 0 and 1")
        if not (
            -1.0 <= self.feedback_min_adjustment
            <= self.feedback_max_adjustment
            <= 1.0
        ):
            raise ValueError("feedback adjustment bounds are invalid")
        if any(value not in {"HARD", "SOFT"} for value in self.ambiguity_severities.values()):
            raise ValueError("ambiguity severities must be HARD or SOFT")
        if not isinstance(self.require_detailed_steps, bool) or not isinstance(
            self.require_mixed_steps, bool
        ):
            raise ValueError("mode requirement rules must be boolean")
        object.__setattr__(
            self,
            "ambiguity_severities",
            MappingProxyType(dict(self.ambiguity_severities)),
        )

    def calculate_confidence(
        self, extraction: float, domain: float, journey: float
    ) -> float:
        self._validate_scores(extraction, domain, journey)
        return round(
            extraction * self.extraction_weight
            + domain * self.domain_weight
            + journey * self.journey_weight,
            4,
        )

    def decide(
        self, overall: float, ambiguities: tuple[str, ...]
    ) -> tuple[ConversionStatus, tuple[str, ...]]:
        decision = self.evaluate(overall, ambiguities, 1.0, 1.0, 1.0)
        return decision.status, decision.warnings

    def evaluate(
        self,
        overall: float,
        ambiguities: tuple[str, ...],
        extraction: float,
        domain: float,
        journey: float,
    ) -> PolicyDecision:
        self._validate_scores(overall, extraction, domain, journey)
        if ambiguities:
            return PolicyDecision(
                ConversionStatus.NEEDS_HUMAN_REVIEW,
                reasons=("HARD_AMBIGUITY",) + ambiguities,
            )

        floor_failures = tuple(
            code
            for value, floor, code in (
                (extraction, self.extraction_floor, "EXTRACTION_CONFIDENCE_BELOW_FLOOR"),
                (domain, self.domain_floor, "DOMAIN_CONFIDENCE_BELOW_FLOOR"),
                (journey, self.journey_floor, "JOURNEY_CONFIDENCE_BELOW_FLOOR"),
            )
            if value < floor
        )
        if floor_failures:
            return PolicyDecision(
                ConversionStatus.NEEDS_HUMAN_REVIEW,
                reasons=floor_failures,
            )
        if overall < self.review_threshold:
            return PolicyDecision(
                ConversionStatus.NEEDS_HUMAN_REVIEW,
                reasons=("OVERALL_CONFIDENCE_BELOW_REVIEW_THRESHOLD",),
            )
        if overall < self.pass_threshold:
            return PolicyDecision(
                ConversionStatus.PASSED_WITH_WARNING,
                warnings=("LOW_CONFIDENCE",),
                reasons=("OVERALL_CONFIDENCE_BELOW_PASS_THRESHOLD",),
            )
        return PolicyDecision(
            ConversionStatus.PASSED,
            reasons=("ALL_CONFIDENCE_GATES_PASSED",),
        )

    @staticmethod
    def _validate_scores(*scores: float) -> None:
        if any(
            isinstance(score, bool)
            or not isinstance(score, (int, float))
            or not 0.0 <= score <= 1.0
            for score in scores
        ):
            raise ValueError("confidence scores must be numeric values in [0,1]")