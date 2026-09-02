from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json

from itirf.composition import RuntimeBundle
from itirf.contracts import (
    AmbiguitySeverity,
    ClientPrincipal,
    ConversionStatus,
    DecisionTraceRecord,
    FrameworkMetadata,
    ResolutionRequest,
    StructuredIntent,
)
from itirf.framework import IntentFramework


SELECTOR_VERSION = "2.0.0"


def _hard_ambiguity_count(result: StructuredIntent) -> int:
    return sum(
        finding.severity == AmbiguitySeverity.HARD
        for finding in result.ambiguity_findings
    )


def _status_rank(status: ConversionStatus) -> int:
    return {
        ConversionStatus.PROVIDER_FAILURE: 0,
        ConversionStatus.NEEDS_HUMAN_REVIEW: 1,
        ConversionStatus.PASSED_WITH_WARNING: 2,
        ConversionStatus.PASSED: 3,
    }[status]


def should_invoke_challenger(result: StructuredIntent) -> bool:
    return (
        result.journey is None
        or result.conversion_status
        in (ConversionStatus.NEEDS_HUMAN_REVIEW, ConversionStatus.PROVIDER_FAILURE)
        or _hard_ambiguity_count(result) > 0
    )


def challenger_strictly_improves(
    baseline: StructuredIntent,
    challenger: StructuredIntent,
) -> tuple[bool, str]:
    if challenger.conversion_status == ConversionStatus.PROVIDER_FAILURE:
        return False, "challenger provider failed"
    if challenger.journey is None:
        return False, "challenger has no configured journey"
    if baseline.journey is not None and challenger.journey != baseline.journey:
        return False, "fallback conflicts with the primary journey"
    if _hard_ambiguity_count(challenger) > _hard_ambiguity_count(baseline):
        return False, "challenger introduces hard ambiguity"
    if len(challenger.steps) < len(baseline.steps):
        return False, "challenger removes resolved steps"
    if baseline.journey is None:
        return True, "challenger adds a configured journey"
    if _status_rank(challenger.conversion_status) > _status_rank(
        baseline.conversion_status
    ):
        return True, "challenger improves the governed conversion status"
    if _hard_ambiguity_count(challenger) < _hard_ambiguity_count(baseline):
        return True, "challenger removes hard ambiguity"
    return False, "challenger does not strictly improve the governed result"


def _with_hybrid_metadata(
    result: StructuredIntent,
    configuration_digest: str,
    outcome: str,
    reason: str,
) -> StructuredIntent:
    metadata = result.metadata
    if metadata is not None:
        metadata = replace(
            metadata,
            provider_name="hybrid-fallback",
            provider_version=SELECTOR_VERSION,
            configuration_digest=configuration_digest,
        )
    trace = result.trace + (
        DecisionTraceRecord(
            sequence=len(result.trace) + 1,
            stage="hybrid_selection",
            outcome=outcome,
            evidence=(reason,),
            rule_id=f"hybrid.selector.{SELECTOR_VERSION}",
        ),
    )
    return replace(result, metadata=metadata, trace=trace)


@dataclass(frozen=True)
class HybridIntentFramework:
    baseline: IntentFramework
    challenger: IntentFramework
    configuration_digest: str

    def resolve(
        self,
        text: str,
        domain_scope: tuple[str, ...] | None = None,
        language: str = "en",
        principal: ClientPrincipal | None = None,
    ) -> StructuredIntent:
        baseline = self.baseline.resolve(text, domain_scope, language, principal)
        if not should_invoke_challenger(baseline):
            return _with_hybrid_metadata(
                baseline,
                self.configuration_digest,
                "PRIMARY_SKIPPED_FALLBACK",
                "primary AI result already satisfies the governed trigger policy",
            )
        challenger = self.challenger.resolve(text, domain_scope, language, principal)
        improved, reason = challenger_strictly_improves(baseline, challenger)
        selected = challenger if improved else baseline
        return _with_hybrid_metadata(
            selected,
            self.configuration_digest,
            "FALLBACK_SELECTED" if improved else "PRIMARY_SELECTED",
            reason,
        )

    def resolve_request(
        self,
        request: ResolutionRequest,
        principal: ClientPrincipal | None = None,
    ) -> StructuredIntent:
        baseline = self.baseline.resolve_request(request, principal)
        if not should_invoke_challenger(baseline):
            return _with_hybrid_metadata(
                baseline,
                self.configuration_digest,
                "PRIMARY_SKIPPED_FALLBACK",
                "primary AI result already satisfies the governed trigger policy",
            )
        challenger = self.challenger.resolve_request(request, principal)
        improved, reason = challenger_strictly_improves(baseline, challenger)
        selected = challenger if improved else baseline
        return _with_hybrid_metadata(
            selected,
            self.configuration_digest,
            "FALLBACK_SELECTED" if improved else "PRIMARY_SELECTED",
            reason,
        )


@dataclass(frozen=True)
class HybridRuntimeBundle(RuntimeBundle):
    challenger_bundle: RuntimeBundle | None = None

    def build_framework(self) -> HybridIntentFramework:
        if self.challenger_bundle is None:
            raise ValueError("hybrid runtime requires a challenger bundle")
        baseline = replace(self, challenger_bundle=None)
        challenger = replace(
            self.challenger_bundle,
            configuration_digest=self.configuration_digest,
            feedback_source=self.feedback_source,
            grammar_rewriter=self.grammar_rewriter,
        )
        return HybridIntentFramework(
            RuntimeBundle.build_framework(baseline),
            challenger.build_framework(),
            self.configuration_digest,
        )


def build_hybrid_runtime_bundle(
    baseline: RuntimeBundle,
    challenger: RuntimeBundle,
) -> HybridRuntimeBundle:
    if baseline.manifest.client_identifier != challenger.manifest.client_identifier:
        raise PermissionError("hybrid providers belong to different clients")
    digest_source = {
        "baseline_configuration": baseline.configuration_digest,
        "challenger_configuration": challenger.configuration_digest,
        "selector_version": SELECTOR_VERSION,
    }
    configuration_digest = hashlib.sha256(
        json.dumps(
            digest_source, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("utf-8")
    ).hexdigest()
    return HybridRuntimeBundle(
        manifest=baseline.manifest,
        provider=baseline.provider,
        domain_packs=baseline.domain_packs,
        policy=baseline.policy,
        configuration_digest=configuration_digest,
        feedback_source=baseline.feedback_source,
        grammar_rewriter=baseline.grammar_rewriter,
        challenger_bundle=challenger,
    )