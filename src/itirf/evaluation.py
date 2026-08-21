from dataclasses import dataclass

from typing import Protocol

from itirf.contracts import ClientPrincipal, ConversionStatus, ExtractedIntent, StructuredIntent
from itirf.framework import IntentFramework


@dataclass(frozen=True)
class EvaluationCase:
    text: str
    expected_domain: str | None
    expected_journey: str | None
    expected_status: ConversionStatus


@dataclass(frozen=True)
class EvaluationReport:
    case_count: int
    domain_accuracy: float
    journey_accuracy: float
    false_pass_rate: float
    false_review_rate: float
    confidence_brier_score: float


class IntentResolver(Protocol):
    def resolve(
        self,
        text: str,
        domain_scope: tuple[str, ...] | None = None,
        language: str = "en",
        principal: ClientPrincipal | None = None,
    ) -> StructuredIntent: ...


@dataclass(frozen=True)
class StrategyMetrics:
    evaluation: EvaluationReport
    missing_journey_rate: float
    review_rate: float
    complete_json_rate: float


@dataclass(frozen=True)
class StrategyComparisonReport:
    baseline: StrategyMetrics
    challenger: StrategyMetrics
    journey_improvements: int
    journey_regressions: int
    review_reduction_rate: float


@dataclass(frozen=True)
class SemanticQualityGates:
    minimum_case_count: int = 1
    minimum_domain_accuracy: float = 0.95
    minimum_journey_accuracy: float = 0.95
    maximum_false_pass_rate: float = 0.01
    maximum_false_review_rate: float = 0.15
    maximum_confidence_brier_score: float = 0.10
    maximum_missing_journey_rate: float = 0.05
    maximum_journey_regressions: int = 0

    def __post_init__(self) -> None:
        rates = (
            self.minimum_domain_accuracy,
            self.minimum_journey_accuracy,
            self.maximum_false_pass_rate,
            self.maximum_false_review_rate,
            self.maximum_confidence_brier_score,
            self.maximum_missing_journey_rate,
        )
        if self.minimum_case_count < 1 or self.maximum_journey_regressions < 0:
            raise ValueError("quality-gate counts are invalid")
        if any(not 0.0 <= value <= 1.0 for value in rates):
            raise ValueError("quality-gate rates must be in [0,1]")


def enforce_evaluation_gates(
    report: EvaluationReport,
    gates: SemanticQualityGates = SemanticQualityGates(),
) -> None:
    failures = []
    if report.case_count < gates.minimum_case_count:
        failures.append("case_count")
    if report.domain_accuracy < gates.minimum_domain_accuracy:
        failures.append("domain_accuracy")
    if report.journey_accuracy < gates.minimum_journey_accuracy:
        failures.append("journey_accuracy")
    if report.false_pass_rate > gates.maximum_false_pass_rate:
        failures.append("false_pass_rate")
    if report.false_review_rate > gates.maximum_false_review_rate:
        failures.append("false_review_rate")
    if report.confidence_brier_score > gates.maximum_confidence_brier_score:
        failures.append("confidence_brier_score")
    if failures:
        raise ValueError("semantic quality gates failed: " + ", ".join(failures))


def enforce_strategy_gates(
    report: StrategyComparisonReport,
    gates: SemanticQualityGates = SemanticQualityGates(),
) -> None:
    enforce_evaluation_gates(report.challenger.evaluation, gates)
    failures = []
    if report.challenger.missing_journey_rate > gates.maximum_missing_journey_rate:
        failures.append("missing_journey_rate")
    if report.journey_regressions > gates.maximum_journey_regressions:
        failures.append("journey_regressions")
    if failures:
        raise ValueError("semantic strategy gates failed: " + ", ".join(failures))


def evaluate_framework(
    framework: IntentFramework,
    cases: tuple[EvaluationCase, ...],
    principal: ClientPrincipal | None = None,
) -> EvaluationReport:
    if not cases:
        raise ValueError("evaluation requires at least one case")
    results = tuple(framework.resolve(case.text, principal=principal) for case in cases)
    return _evaluate_results(cases, results)


def _evaluate_results(
    cases: tuple[EvaluationCase, ...],
    results: tuple[StructuredIntent, ...],
) -> EvaluationReport:
    domain_cases = tuple(
        (case, result)
        for case, result in zip(cases, results, strict=True)
        if case.expected_domain is not None
    )
    journey_cases = tuple(
        (case, result)
        for case, result in zip(cases, results, strict=True)
        if case.expected_journey is not None
    )
    expected_eligible = tuple(
        case.expected_status
        in (ConversionStatus.PASSED, ConversionStatus.PASSED_WITH_WARNING)
        for case in cases
    )
    blocked_count = sum(not eligible for eligible in expected_eligible)
    eligible_count = sum(expected_eligible)
    false_passes = sum(
        not expected and result.ready_for_rag_retrieval
        for expected, result in zip(expected_eligible, results, strict=True)
    )
    false_reviews = sum(
        expected and result.human_review_required
        for expected, result in zip(expected_eligible, results, strict=True)
    )
    brier = sum(
        (
            (result.confidence.overall if result.confidence else 0.0)
            - float(expected)
        )
        ** 2
        for expected, result in zip(expected_eligible, results, strict=True)
    ) / len(cases)
    return EvaluationReport(
        case_count=len(cases),
        domain_accuracy=(
            sum(result.domain == case.expected_domain for case, result in domain_cases)
            / len(domain_cases)
            if domain_cases
            else 1.0
        ),
        journey_accuracy=(
            sum(
                result.journey == case.expected_journey
                for case, result in journey_cases
            )
            / len(journey_cases)
            if journey_cases
            else 1.0
        ),
        false_pass_rate=false_passes / blocked_count if blocked_count else 0.0,
        false_review_rate=false_reviews / eligible_count if eligible_count else 0.0,
        confidence_brier_score=round(brier, 6),
    )


def compare_resolution_strategies(
    baseline: IntentResolver,
    challenger: IntentResolver,
    cases: tuple[EvaluationCase, ...],
    principal: ClientPrincipal | None = None,
) -> StrategyComparisonReport:
    if not cases:
        raise ValueError("evaluation requires at least one case")
    baseline_results = tuple(
        baseline.resolve(case.text, principal=principal) for case in cases
    )
    challenger_results = tuple(
        challenger.resolve(case.text, principal=principal) for case in cases
    )

    def metrics(results: tuple[StructuredIntent, ...]):
        evaluation = _evaluate_results(cases, results)
        return StrategyMetrics(
            evaluation,
            sum(result.journey is None for result in results) / len(results),
            sum(result.human_review_required for result in results) / len(results),
            sum(
                result.domain is not None
                and result.journey is not None
                and result.confidence is not None
                and result.metadata is not None
                for result in results
            )
            / len(results),
        )

    baseline_metrics = metrics(baseline_results)
    challenger_metrics = metrics(challenger_results)
    journey_improvements = sum(
        baseline_result.journey != case.expected_journey
        and challenger_result.journey == case.expected_journey
        for case, baseline_result, challenger_result in zip(
            cases, baseline_results, challenger_results, strict=True
        )
    )
    journey_regressions = sum(
        baseline_result.journey == case.expected_journey
        and challenger_result.journey != case.expected_journey
        for case, baseline_result, challenger_result in zip(
            cases, baseline_results, challenger_results, strict=True
        )
    )
    baseline_reviews = baseline_metrics.review_rate
    review_reduction_rate = (
        (baseline_reviews - challenger_metrics.review_rate) / baseline_reviews
        if baseline_reviews
        else 0.0
    )
    return StrategyComparisonReport(
        baseline_metrics,
        challenger_metrics,
        journey_improvements,
        journey_regressions,
        round(review_reduction_rate, 6),
    )