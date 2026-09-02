from __future__ import annotations

import hashlib
from dataclasses import replace

from itirf.contracts import (
    AmbiguityFinding,
    AmbiguitySeverity,
    ConfidenceBreakdown,
    ConversionStatus,
    DecisionTraceRecord,
    EvidenceReference,
    ExpectedResult,
    ExtractedIntent,
    FieldSuggestion,
    FrameworkMetadata,
    IntentMode,
    IntentStep,
    Phase2Handoff,
    ProviderFailure,
    ResolutionCandidate,
    ReviewRequirement,
    StructuredIntent,
)
from itirf.domain import DomainPack
from itirf.kernel.ambiguity import evaluate_ambiguities
from itirf.kernel.expansion import expand_journey, resolve_steps
from itirf.kernel.normalization import (
    DefaultSpellingNormalizer,
    SemanticEquivalenceGate,
    normalize_phrase,
    normalize_step,
)
from itirf.kernel.ranking import find_domain, rank_domains, rank_journeys
from itirf.kernel.validation import validate_extraction, validate_input, validate_output
from itirf.feedback import FeedbackAdjustment, apply_feedback
from itirf.policy import DecisionPolicy
from itirf.ports import IntentProvider
from itirf.ports import MalformedProviderOutputError, ProviderError
from itirf.ports.extensions import FeedbackSource, GrammarRewriter, IntentNormalizer
from itirf.version import __version__


CONTRACT_VERSION = "1.6.0"


class IntentPipeline:
    def __init__(
        self,
        provider: IntentProvider,
        domain_packs: tuple[DomainPack, ...],
        policy: DecisionPolicy | None = None,
        feedback_source: FeedbackSource | None = None,
        client_identifier: str = "",
        configuration_digest: str = "",
        normalizer: IntentNormalizer | None = None,
        grammar_rewriter: GrammarRewriter | None = None,
    ) -> None:
        self._provider = provider
        if not domain_packs:
            raise ValueError("at least one explicit domain pack is required")
        self._domain_packs = domain_packs
        self._policy = policy or DecisionPolicy()
        self._feedback_source = feedback_source
        self._client_identifier = client_identifier
        self._configuration_digest = configuration_digest
        self._normalizer = normalizer or DefaultSpellingNormalizer(domain_packs)
        self._grammar_rewriter = grammar_rewriter
        self._semantic_gate = SemanticEquivalenceGate()
        identifiers = [domain.identifier for domain in self._domain_packs]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("domain-pack identifiers must be unique")

    def run(
        self,
        text: str,
        domain_scope: tuple[str, ...] | None = None,
        language: str = "en",
    ) -> StructuredIntent:
        validate_input(text)
        active_packs = self._packs_for_scope(domain_scope)
        capabilities = getattr(self._provider, "capabilities", None)
        if capabilities is not None and language not in capabilities.supported_languages:
            raise ValueError(
                f"provider {capabilities.name!r} does not support language {language!r}"
            )
        trace = [
            DecisionTraceRecord(
                sequence=1,
                stage="input_validation",
                outcome="VALID",
                evidence=(text,),
                rule_id="validation.non_empty_input",
            )
        ]
        preprocessing = self._normalizer.normalize(text)
        trace.append(
            DecisionTraceRecord(
                sequence=2,
                stage="spelling_normalization",
                outcome="CORRECTED" if preprocessing.corrections else "UNCHANGED",
                evidence=tuple(
                    f"{correction.original}->{correction.corrected}:"
                    f"distance={correction.edit_distance}"
                    for correction in preprocessing.corrections
                ),
                rule_id="normalization.ontology_spelling",
                references=(
                    EvidenceReference("source_text", "original", text),
                    EvidenceReference(
                        "source_text", "provider_input", preprocessing.corrected_text
                    ),
                ),
            )
        )
        rewrite = None
        rewrite_error = ""
        if self._grammar_rewriter is not None:
            try:
                rewrite = self._grammar_rewriter.rewrite(preprocessing.corrected_text)
            except Exception as error:
                rewrite_error = str(error) or type(error).__name__
        rewrite_outcome = "DISABLED"
        if self._grammar_rewriter is not None:
            rewrite_outcome = (
                "UNAVAILABLE"
                if rewrite_error
                else "PROPOSED"
                if rewrite
                else "UNCHANGED"
            )
        trace.append(
            DecisionTraceRecord(
                sequence=3,
                stage="grammar_rewrite",
                outcome=rewrite_outcome,
                evidence=(rewrite_error,) if rewrite_error else (),
                rule_id="normalization.grammar_rewrite",
                references=(
                    EvidenceReference(
                        "source_text",
                        "proposed_rewrite",
                        rewrite.text if rewrite is not None else None,
                    ),
                ),
            )
        )
        gate_violations = (
            self._semantic_gate.violations(
                preprocessing.corrected_text, rewrite.text
            )
            if rewrite is not None
            else ()
        )
        try:
            baseline = self._extract_and_validate(
                preprocessing.corrected_text, capabilities
            )
            feedback = (
                self._feedback_source.adjustments(baseline)
                if self._feedback_source is not None
                else ()
            )
            baseline = self._canonicalize_extraction(
                baseline, active_packs, feedback
            )
            extracted = baseline
            equivalence_outcome = "SKIPPED"
            if rewrite is not None and rewrite.text != preprocessing.corrected_text:
                equivalence_outcome = "REJECTED"
                if not gate_violations:
                    try:
                        candidate = self._extract_and_validate(
                            rewrite.text, capabilities
                        )
                        candidate = self._canonicalize_extraction(
                            candidate, active_packs, feedback
                        )
                    except Exception as error:
                        gate_violations = (
                            f"candidate_extraction_failed:{type(error).__name__}",
                        )
                    else:
                        if self._extractions_agree(baseline, candidate):
                            extracted = candidate
                            equivalence_outcome = "ACCEPTED"
        except Exception as error:
            return self._provider_failure(text, error, trace, active_packs)
        trace.append(
            DecisionTraceRecord(
                sequence=4,
                stage="semantic_equivalence",
                outcome=equivalence_outcome,
                evidence=gate_violations,
                rule_id="normalization.dual_extraction_agreement",
                references=(
                    EvidenceReference(
                        "source_text", "selected_provider_input", extracted.source_text
                    ),
                ),
            )
        )
        trace.append(
            DecisionTraceRecord(
                sequence=5,
                stage="extraction",
                outcome="EXTRACTED",
                evidence=tuple(
                    value
                    for value in (
                        extracted.proposed_domain,
                        extracted.proposed_journey,
                        extracted.business_action,
                        extracted.business_object,
                    )
                    if value
                ),
                rule_id="provider.extract",
                references=(
                    EvidenceReference("provider", "source_text", extracted.source_text),
                ),
            )
        )
        normalized_text = normalize_phrase(extracted.source_text)
        trace.append(
            DecisionTraceRecord(
                sequence=6,
                stage="normalization",
                outcome=normalized_text,
                evidence=(extracted.intent_mode.value,),
                rule_id="normalization.private_ontology",
                references=(
                    EvidenceReference("source_text", "normalized", normalized_text),
                    EvidenceReference(
                        "canonical_field", "business_action", extracted.business_action or ""
                    ),
                    EvidenceReference(
                        "canonical_field", "business_object", extracted.business_object or ""
                    ),
                ),
            )
        )
        suggestions = self._suggest_missing_fields(extracted, active_packs)
        trace.append(
            DecisionTraceRecord(
                sequence=7,
                stage="suggestion_generation",
                outcome="SUGGESTED" if suggestions else "NO_SUGGESTIONS",
                evidence=tuple(
                    f"{suggestion.field}={suggestion.value}"
                    for suggestion in suggestions
                ),
                rule_id="suggestion.policy_limited",
                references=tuple(
                    reference
                    for suggestion in suggestions
                    for reference in suggestion.evidence_refs
                ),
            )
        )
        baseline_domain_candidates = self._resolve_domains(extracted, active_packs)
        domain_candidates = apply_feedback(
            baseline_domain_candidates,
            feedback,
            "domain",
            self._policy.feedback_min_adjustment,
            self._policy.feedback_max_adjustment,
        )
        trace.append(
            DecisionTraceRecord(
                sequence=8,
                stage="domain_ranking",
                outcome=(
                    domain_candidates[0].identifier
                    if domain_candidates
                    else "NO_DOMAIN_MATCH"
                ),
                evidence=tuple(
                    evidence
                    for candidate in domain_candidates
                    for evidence in candidate.evidence
                ),
                rule_id="domain.weighted_vocabulary",
                references=tuple(
                    reference
                    for candidate in domain_candidates
                    for reference in candidate.evidence_refs
                ),
            )
        )
        selected_domain = self._find_domain(
            domain_candidates[0].identifier if domain_candidates else None,
            active_packs,
        )
        baseline_journey_candidates = self._resolve_journey(extracted, selected_domain)
        journey_candidates = apply_feedback(
            baseline_journey_candidates,
            feedback,
            "journey",
            self._policy.feedback_min_adjustment,
            self._policy.feedback_max_adjustment,
        )
        trace.append(
            DecisionTraceRecord(
                sequence=9,
                stage="journey_ranking",
                outcome=(
                    journey_candidates[0].identifier
                    if journey_candidates
                    else "PROCEDURAL_STEPS"
                    if extracted.intent_mode == IntentMode.DETAILED_PROCEDURAL
                    and extracted.steps
                    else "NO_JOURNEY_MATCH"
                ),
                evidence=tuple(
                    evidence
                    for candidate in journey_candidates
                    for evidence in candidate.evidence
                ),
                rule_id="journey.action_object_signature",
                references=tuple(
                    reference
                    for candidate in journey_candidates
                    for reference in candidate.evidence_refs
                ),
            )
        )
        baseline_domain = self._find_domain(
            baseline_domain_candidates[0].identifier
            if baseline_domain_candidates
            else None,
            active_packs,
        )
        baseline_journeys = self._resolve_journey(extracted, baseline_domain)
        baseline_findings = self._find_ambiguities(
            extracted,
            baseline_domain_candidates,
            baseline_journeys,
            active_packs,
        )
        adjusted_findings = self._find_ambiguities(
            extracted, domain_candidates, journey_candidates, active_packs
        )
        ambiguity_findings = tuple(
            {finding.code: finding for finding in baseline_findings + adjusted_findings}.values()
        )
        ambiguities = tuple(finding.code for finding in ambiguity_findings)
        hard_ambiguities = tuple(
            finding.code
            for finding in ambiguity_findings
            if finding.severity == AmbiguitySeverity.HARD
        )
        soft_warnings = tuple(
            finding.code
            for finding in ambiguity_findings
            if finding.severity == AmbiguitySeverity.SOFT
        )
        trace.append(
            DecisionTraceRecord(
                sequence=10,
                stage="ambiguity_evaluation",
                outcome="AMBIGUOUS" if ambiguities else "CLEAR",
                evidence=ambiguities,
                rule_id="ambiguity.rules",
                references=tuple(
                    reference
                    for finding in ambiguity_findings
                    for reference in finding.evidence_refs
                ),
            )
        )

        domain_confidence = domain_candidates[0].confidence if domain_candidates else 0.0
        journey_confidence = (
            journey_candidates[0].confidence
            if journey_candidates
            else 1.0
            if extracted.intent_mode == IntentMode.DETAILED_PROCEDURAL
            and extracted.steps
            else 0.0
        )
        extraction_confidence = extracted.confidence or 0.0
        overall = self._policy.calculate_confidence(
            extraction_confidence, domain_confidence, journey_confidence
        )
        confidence = ConfidenceBreakdown(
            extraction=extraction_confidence,
            domain=domain_confidence,
            journey=journey_confidence,
            overall=overall,
        )
        trace.append(
            DecisionTraceRecord(
                sequence=11,
                stage="confidence_evaluation",
                outcome=f"{overall:.4f}",
                evidence=(
                    f"extraction={extraction_confidence:.4f}",
                    f"domain={domain_confidence:.4f}",
                    f"journey={journey_confidence:.4f}",
                ) + tuple(
                    f"feedback={item.identifier}:{item.target_type}:"
                    f"{item.target_identifier}:{item.value:+.4f}"
                    for item in feedback
                ),
                rule_id="confidence.weighted_components",
                references=(
                    EvidenceReference("policy", self._policy.identifier, self._policy.version),
                ),
            )
        )

        policy_decision = self._policy.evaluate(
            overall,
            hard_ambiguities,
            extraction_confidence,
            domain_confidence,
            journey_confidence,
        )
        status = policy_decision.status
        if soft_warnings and status == ConversionStatus.PASSED:
            status = ConversionStatus.PASSED_WITH_WARNING
        warnings = policy_decision.warnings + soft_warnings
        trace.append(
            DecisionTraceRecord(
                sequence=12,
                stage="policy_decision",
                outcome=status.value,
                evidence=policy_decision.reasons + warnings,
                rule_id="policy.evaluate",
                references=(
                    EvidenceReference("policy", self._policy.identifier, self._policy.version),
                ),
            )
        )
        journey = journey_candidates[0].identifier if journey_candidates else None
        steps = (
            self._resolve_steps(extracted, journey, selected_domain)
            if status != ConversionStatus.NEEDS_HUMAN_REVIEW
            else ()
        )
        expansion_outcome = "SKIPPED"
        if steps:
            expansion_outcome = {
                IntentMode.HIGH_LEVEL_JOURNEY: "EXPANDED",
                IntentMode.DETAILED_PROCEDURAL: "PRESERVED",
                IntentMode.MIXED: "MERGED",
            }[extracted.intent_mode]
        trace.append(
            DecisionTraceRecord(
                sequence=13,
                stage="journey_expansion",
                outcome=expansion_outcome,
                evidence=tuple(step.intent for step in steps),
                rule_id="expansion.intent_mode",
                references=tuple(
                    reference for step in steps for reference in step.evidence
                ),
            )
        )

        metadata = self._build_metadata(active_packs)
        expected_results = extracted.expected_results
        if not expected_results and extracted.expected_outcome:
            expected_results = (ExpectedResult(extracted.expected_outcome),)
        eligible = status in (
            ConversionStatus.PASSED,
            ConversionStatus.PASSED_WITH_WARNING,
        )
        handoff = Phase2Handoff(
            contract_version=CONTRACT_VERSION,
            eligible=eligible,
            status=status,
            domain=domain_candidates[0].identifier if domain_candidates else None,
            journey=journey,
            steps=steps,
            entities=extracted.entities,
            preconditions=extracted.preconditions,
            expected_results=expected_results,
            warnings=warnings,
        )

        trace.append(
            DecisionTraceRecord(
                sequence=14,
                stage="output_validation",
                outcome="VALID",
                evidence=(status.value,),
                rule_id="validation.output_consistency",
            )
        )
        result = StructuredIntent(
            source_text=text,
            conversion_status=status,
            ready_for_rag_retrieval=eligible,
            human_review_required=status == ConversionStatus.NEEDS_HUMAN_REVIEW,
            domain=domain_candidates[0].identifier if domain_candidates else None,
            journey=journey,
            steps=steps,
            ambiguities=ambiguities,
            ambiguity_findings=ambiguity_findings,
            warnings=warnings,
            decision_reasons=policy_decision.reasons,
            suggestions=suggestions,
            confidence=confidence,
            domain_candidates=domain_candidates,
            journey_candidates=journey_candidates,
            metadata=metadata,
            trace=tuple(trace),
            entities=extracted.entities,
            preconditions=extracted.preconditions,
            expected_results=expected_results,
            review_requirement=ReviewRequirement(
                required=not eligible,
                reasons=hard_ambiguities + policy_decision.reasons if not eligible else (),
            ),
            phase2_handoff=handoff,
        )
        validate_output(result)
        return result

    def _provider_failure(
        self,
        text: str,
        error: Exception,
        trace: list[DecisionTraceRecord],
        domain_packs: tuple[DomainPack, ...],
    ) -> StructuredIntent:
        code = error.code if isinstance(error, ProviderError) else "PROVIDER_EXTRACTION_FAILED"
        retryable = error.retryable if isinstance(error, ProviderError) else False
        failure = ProviderFailure(
            code=code,
            message=str(error) or type(error).__name__,
            retryable=retryable,
        )
        trace.extend(
            (
                DecisionTraceRecord(
                    sequence=len(trace) + 1,
                    stage="extraction",
                    outcome=ConversionStatus.PROVIDER_FAILURE.value,
                    evidence=(type(error).__name__, failure.message),
                    rule_id="provider.extract",
                ),
                DecisionTraceRecord(
                    sequence=len(trace) + 2,
                    stage="output_validation",
                    outcome="VALID",
                    evidence=(ConversionStatus.PROVIDER_FAILURE.value,),
                    rule_id="validation.output_consistency",
                ),
            )
        )
        result = StructuredIntent(
            source_text=text,
            conversion_status=ConversionStatus.PROVIDER_FAILURE,
            ready_for_rag_retrieval=False,
            human_review_required=False,
            domain=None,
            journey=None,
            decision_reasons=(failure.code,),
            metadata=self._build_metadata(domain_packs),
            trace=tuple(trace),
            review_requirement=ReviewRequirement(False, (failure.code,)),
            provider_failure=failure,
            phase2_handoff=Phase2Handoff(
                contract_version=CONTRACT_VERSION,
                eligible=False,
                status=ConversionStatus.PROVIDER_FAILURE,
                domain=None,
                journey=None,
            ),
        )
        validate_output(result)
        return result

    def _extract_and_validate(
        self, text: str, capabilities
    ) -> ExtractedIntent:
        extracted = self._provider.extract(text)
        validate_extraction(extracted)
        if (
            capabilities is not None
            and extracted.intent_mode not in capabilities.supported_modes
        ):
            raise MalformedProviderOutputError(
                f"provider returned unsupported mode {extracted.intent_mode.value}"
            )
        return extracted

    @staticmethod
    def _extractions_agree(
        baseline: ExtractedIntent, candidate: ExtractedIntent
    ) -> bool:
        return all(
            getattr(baseline, field) == getattr(candidate, field)
            for field in (
                "intent_mode",
                "business_action",
                "business_object",
                "expected_outcome",
                "steps",
                "entities",
                "preconditions",
                "expected_results",
                "proposed_domain",
                "proposed_journey",
            )
        )

    def _build_metadata(
        self, domain_packs: tuple[DomainPack, ...] | None = None
    ) -> FrameworkMetadata:
        enabled_packs = domain_packs or self._domain_packs
        provider_name = str(
            getattr(self._provider, "name", type(self._provider).__name__)
        )
        provider_version = str(getattr(self._provider, "version", "unknown"))
        digest_parts = [
            domain.content_digest for domain in enabled_packs if domain.content_digest
        ]
        if self._policy.content_digest:
            digest_parts.append(self._policy.content_digest)
        configuration_digest = self._configuration_digest or (
            hashlib.sha256("|".join(digest_parts).encode("ascii")).hexdigest()
            if digest_parts
            else ""
        )
        return FrameworkMetadata(
            framework_version=__version__,
            contract_version=CONTRACT_VERSION,
            provider_name=provider_name,
            provider_version=provider_version,
            domain_packs=tuple(
                f"{domain.identifier}@{domain.version}" for domain in enabled_packs
            ),
            policy=f"{self._policy.identifier}@{self._policy.version}",
            client_identifier=self._client_identifier,
            configuration_digest=configuration_digest,
            schema_version=CONTRACT_VERSION,
            confidence_strategy=self._policy.confidence_strategy,
        )

    def _find_ambiguities(
        self,
        extracted: ExtractedIntent,
        domain_candidates: tuple[ResolutionCandidate, ...],
        journey_candidates: tuple[ResolutionCandidate, ...],
        domain_packs: tuple[DomainPack, ...] | None = None,
    ) -> tuple[AmbiguityFinding, ...]:
        selected_domain = self._find_domain(
            domain_candidates[0].identifier if domain_candidates else None,
            domain_packs,
        )
        return evaluate_ambiguities(
            extracted,
            domain_candidates,
            journey_candidates,
            selected_domain,
            self._policy,
        )

    def _suggest_missing_fields(
        self,
        extracted: ExtractedIntent,
        domain_packs: tuple[DomainPack, ...] | None = None,
    ) -> tuple[FieldSuggestion, ...]:
        enabled_packs = domain_packs or self._domain_packs
        suggestions: dict[tuple[str, str], FieldSuggestion] = {}
        normalized = extracted.source_text.casefold()

        if not extracted.business_action and extracted.business_object:
            for domain_pack in enabled_packs:
                for phrase, (value, confidence) in domain_pack.action_aliases.items():
                    if phrase in normalized:
                        suggestion = FieldSuggestion(
                            field="business_action",
                            value=value,
                            confidence=confidence,
                            reason="Phrase and business object match a configured journey",
                            evidence=(phrase, extracted.business_object),
                            evidence_refs=(
                                EvidenceReference("action_alias", phrase, value),
                                EvidenceReference(
                                    "extracted_field",
                                    "business_object",
                                    extracted.business_object,
                                ),
                            ),
                        )
                        suggestions[(suggestion.field, suggestion.value)] = suggestion

                for journey in domain_pack.journeys:
                    if journey.business_object != extracted.business_object:
                        continue
                    key = ("business_action", journey.action)
                    suggestions.setdefault(
                        key,
                        FieldSuggestion(
                            field="business_action",
                            value=journey.action,
                            confidence=self._policy.suggestion_floor,
                            reason="Business object matches a configured journey",
                            evidence=(extracted.business_object, journey.identifier),
                            evidence_refs=(
                                EvidenceReference(
                                    "journey_signature", journey.identifier, journey.action
                                ),
                            ),
                        ),
                    )

        if extracted.business_action and not extracted.business_object:
            for domain_pack in enabled_packs:
                for journey in domain_pack.journeys:
                    if journey.action == extracted.business_action:
                        suggestion = FieldSuggestion(
                            field="business_object",
                            value=journey.business_object,
                            confidence=0.70,
                            reason="Action matches a configured journey",
                            evidence=(extracted.business_action, journey.identifier),
                            evidence_refs=(
                                EvidenceReference(
                                    "journey_signature",
                                    journey.identifier,
                                    journey.business_object,
                                ),
                            ),
                        )
                        suggestions[(suggestion.field, suggestion.value)] = suggestion

        ranked = sorted(
            (
                item
                for item in suggestions.values()
                if item.confidence >= self._policy.suggestion_floor
            ),
            key=lambda item: (-item.confidence, item.value),
        )
        return tuple(ranked[: self._policy.suggestion_limit])

    @staticmethod
    def _canonicalize_extraction(
        extracted: ExtractedIntent,
        domain_packs: tuple[DomainPack, ...],
        feedback: tuple[FeedbackAdjustment, ...] = (),
    ) -> ExtractedIntent:
        normalized_text = normalize_phrase(extracted.source_text)

        def canonical_value(
            current: str | None,
            configured: set[str],
            aliases: tuple[tuple[str, str, float], ...],
        ) -> str | None:
            if current in configured:
                return current
            matches = tuple(
                (phrase, target, confidence)
                for phrase, target, confidence in aliases
                if f" {normalize_phrase(phrase)} " in f" {normalized_text} "
            )
            if not matches:
                return current
            return max(
                matches,
                key=lambda item: (item[2], len(normalize_phrase(item[0])), item[0]),
            )[1]

        actions = {journey.action for pack in domain_packs for journey in pack.journeys}
        objects = {
            journey.business_object
            for pack in domain_packs
            for journey in pack.journeys
        }
        proposed_journey = next(
            (
                journey
                for pack in domain_packs
                if pack.identifier == extracted.proposed_domain
                for journey in pack.journeys
                if journey.identifier == extracted.proposed_journey
            ),
            None,
        )
        initial_action = extracted.business_action
        initial_object = extracted.business_object
        if proposed_journey is not None:
            initial_action = initial_action or proposed_journey.action
            initial_object = initial_object or proposed_journey.business_object
        intent_mode = extracted.intent_mode
        if (
            proposed_journey is not None
            and not extracted.steps
            and intent_mode in (IntentMode.DETAILED_PROCEDURAL, IntentMode.MIXED)
        ):
            intent_mode = IntentMode.HIGH_LEVEL_JOURNEY
        action_aliases = tuple(
            (phrase, target, confidence)
            for pack in domain_packs
            for phrase, (target, confidence) in pack.action_aliases.items()
        ) + tuple(
            (item.source_phrase, item.target_identifier, item.value)
            for item in feedback
            if item.target_type == "action_alias"
            and item.target_identifier in actions
        )
        object_aliases = tuple(
            (phrase, target, confidence)
            for pack in domain_packs
            for phrase, (target, confidence) in pack.object_aliases.items()
        ) + tuple(
            (item.source_phrase, item.target_identifier, item.value)
            for item in feedback
            if item.target_type == "object_alias"
            and item.target_identifier in objects
        )
        business_action = canonical_value(
            initial_action, actions, action_aliases
        )
        business_object = canonical_value(
            initial_object, objects, object_aliases
        )
        semantic_domains: list[tuple[str, float]] = []
        for pack in domain_packs:
            alias_confidences = tuple(
                confidence
                for phrase, (target, confidence) in (
                    tuple(pack.action_aliases.items())
                    + tuple(pack.object_aliases.items())
                )
                if target in {business_action, business_object}
                and f" {normalize_phrase(phrase)} " in f" {normalized_text} "
            )
            has_signature = any(
                journey.action == business_action
                and journey.business_object == business_object
                for journey in pack.journeys
            )
            if alias_confidences and has_signature:
                semantic_domains.append((pack.identifier, max(alias_confidences)))
        proposed_domain = extracted.proposed_domain
        domain_confidence = extracted.domain_confidence
        if proposed_domain is None and len(semantic_domains) == 1:
            proposed_domain, domain_confidence = semantic_domains[0]

        return replace(
            extracted,
            intent_mode=intent_mode,
            business_action=business_action,
            business_object=business_object,
            proposed_domain=proposed_domain,
            domain_confidence=domain_confidence,
        )

    def _resolve_domains(
        self,
        extracted: ExtractedIntent,
        domain_packs: tuple[DomainPack, ...] | None = None,
    ) -> tuple[ResolutionCandidate, ...]:
        return rank_domains(extracted, domain_packs or self._domain_packs)

    def _resolve_journey(
        self, extracted: ExtractedIntent, domain_pack: DomainPack | None
    ) -> tuple[ResolutionCandidate, ...]:
        return rank_journeys(extracted, domain_pack)

    def _find_domain(
        self,
        identifier: str | None,
        domain_packs: tuple[DomainPack, ...] | None = None,
    ) -> DomainPack | None:
        return find_domain(domain_packs or self._domain_packs, identifier)

    def _packs_for_scope(
        self, domain_scope: tuple[str, ...] | None
    ) -> tuple[DomainPack, ...]:
        if domain_scope is None:
            return self._domain_packs
        if not domain_scope:
            raise ValueError("domain scope must not be empty")
        requested = set(domain_scope)
        available = {pack.identifier for pack in self._domain_packs}
        unknown = sorted(requested - available)
        if unknown:
            raise ValueError(f"unknown domains in scope: {', '.join(unknown)}")
        return tuple(pack for pack in self._domain_packs if pack.identifier in requested)

    def _resolve_steps(
        self,
        extracted: ExtractedIntent,
        journey_identifier: str | None,
        domain_pack: DomainPack | None,
    ) -> tuple[IntentStep, ...]:
        return resolve_steps(extracted, journey_identifier, domain_pack)

    @staticmethod
    def _normalize_step(value: str) -> str:
        return normalize_step(value)

    @staticmethod
    def _normalize_phrase(value: str) -> str:
        return normalize_phrase(value)

    @staticmethod
    def _expand(
        journey_identifier: str | None, domain_pack: DomainPack | None
    ) -> tuple[IntentStep, ...]:
        return expand_journey(journey_identifier, domain_pack)
