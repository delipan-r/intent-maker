from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import Callable
from uuid import uuid4

from itirf.audit import AuditEvent, AuditSink
from itirf.contracts import (
    ClientPrincipal,
    ConversionStatus,
    ReviewCase,
    ReviewerCorrection,
    ReviewHistoryEntry,
    ReviewStatus,
    StructuredIntent,
    authorize_principal,
)
from itirf.composition import RuntimeBundle
from itirf.ports.review import ReviewRepository
from itirf.feedback import FeedbackAdjustment
from itirf.ports.extensions import DecisionSink, FeedbackSink
from itirf.replay import replay_extraction


class ReviewService:
    def __init__(
        self,
        repository: ReviewRepository,
        client_identifier: str,
        principal: ClientPrincipal,
        now: Callable[[], str] | None = None,
        identifier_factory: Callable[[], str] | None = None,
        decision_sink: DecisionSink | None = None,
        audit_sink: AuditSink | None = None,
    ) -> None:
        if not client_identifier.strip():
            raise ValueError("review service client identifier is required")
        authorize_principal(principal, client_identifier, "reviewer")
        self._repository = repository
        self._client_identifier = client_identifier
        self._principal = principal
        self._now = now or (lambda: datetime.now(timezone.utc).isoformat())
        self._identifier_factory = identifier_factory or (lambda: str(uuid4()))
        self._decision_sink = decision_sink
        self._audit_sink = audit_sink

    def create(self, result: StructuredIntent) -> ReviewCase:
        if result.conversion_status != ConversionStatus.NEEDS_HUMAN_REVIEW:
            raise ValueError("only review-required results can create review cases")
        timestamp = self._now()
        entry = ReviewHistoryEntry(
            1, ReviewStatus.PENDING, self._principal.subject, timestamp
        )
        case = ReviewCase(
            self._identifier_factory(),
            self._client_identifier,
            result,
            ReviewStatus.PENDING,
            timestamp,
            timestamp,
            history=(entry,),
        )
        self._repository.create(case)
        self._audit("review.created", case.identifier, timestamp)
        return case

    def get(self, identifier: str) -> ReviewCase:
        return self._repository.get(identifier)

    def list(self, status: ReviewStatus | None = None) -> tuple[ReviewCase, ...]:
        return self._repository.list(status)

    def approve(
        self,
        identifier: str,
        corrections: tuple[ReviewerCorrection, ...] = (),
        reason: str = "",
    ) -> ReviewCase:
        return self._transition(
            identifier, ReviewStatus.APPROVED, reason, corrections
        )

    def reject(self, identifier: str, reason: str) -> ReviewCase:
        if not reason.strip():
            raise ValueError("rejection reason is required")
        return self._transition(identifier, ReviewStatus.REJECTED, reason)

    def archive(self, identifier: str, reason: str = "") -> ReviewCase:
        current = self.get(identifier)
        if current.status not in (
            ReviewStatus.APPROVED,
            ReviewStatus.RESOLVED,
            ReviewStatus.REJECTED,
        ):
            raise ValueError("only terminal review cases can be archived")
        return self._transition(identifier, ReviewStatus.ARCHIVED, reason)

    def resolve_approved(
        self,
        identifier: str,
        bundle: RuntimeBundle,
    ) -> ReviewCase:
        current = self.get(identifier)
        if bundle.manifest.client_identifier != self._client_identifier:
            raise PermissionError("runtime client does not match review service binding")
        if current.status != ReviewStatus.APPROVED:
            raise ValueError("only approved review cases can be re-resolved")
        approval = next(
            entry
            for entry in reversed(current.history)
            if entry.status == ReviewStatus.APPROVED
        )
        corrections = self._correction_map(approval.corrections)
        source_text = corrections.get("source_text", current.result.source_text)
        extracted = bundle.provider.extract(source_text)
        domain = corrections.get("domain", current.result.domain)
        journey = corrections.get("journey", current.result.journey)

        selected_pack = None
        if domain:
            selected_pack = next(
                (pack for pack in bundle.domain_packs if pack.identifier == domain),
                None,
            )
            if selected_pack is None:
                raise ValueError(f"corrected domain is not configured: {domain}")
        if journey:
            matching_journeys = tuple(
                (pack, definition)
                for pack in bundle.domain_packs
                if selected_pack is None or pack == selected_pack
                for definition in pack.journeys
                if definition.identifier == journey
            )
            if len(matching_journeys) != 1:
                raise ValueError(f"corrected journey is not uniquely configured: {journey}")
            selected_pack, journey_definition = matching_journeys[0]
            domain = selected_pack.identifier
            extracted = replace(
                extracted,
                business_action=journey_definition.action,
                business_object=journey_definition.business_object,
            )

        extracted = replace(
            extracted,
            source_text=source_text,
            business_action=corrections.get(
                "business_action", extracted.business_action
            ),
            business_object=corrections.get(
                "business_object", extracted.business_object
            ),
            expected_outcome=corrections.get(
                "expected_outcome", extracted.expected_outcome
            ),
        )
        final_result = replay_extraction(
            bundle,
            extracted,
            self._principal,
            (domain,) if domain else None,
        )
        if not final_result.eligible_for_automation:
            raise ValueError("approved corrections did not produce an eligible result")
        if domain and final_result.domain != domain:
            raise ValueError("resolved domain does not match approved correction")
        if journey and final_result.journey != journey:
            raise ValueError("resolved journey does not match approved correction")

        timestamp = self._now()
        entry = ReviewHistoryEntry(
            current.revision + 1,
            ReviewStatus.RESOLVED,
            self._principal.subject,
            timestamp,
            "Approved corrections applied and re-resolved",
            approval.corrections,
        )
        updated = replace(
            current,
            status=ReviewStatus.RESOLVED,
            updated_at=timestamp,
            revision=current.revision + 1,
            history=current.history + (entry,),
            final_result=final_result,
        )
        self._repository.save(updated, current.revision)
        self._audit("review.resolved", identifier, timestamp)
        return updated

    def publish_feedback(
        self,
        identifier: str,
        adjustments: tuple[FeedbackAdjustment, ...],
        sink: FeedbackSink,
    ) -> None:
        case = self.get(identifier)
        if case.status != ReviewStatus.APPROVED:
            raise ValueError("feedback requires an approved review case")
        for adjustment in adjustments:
            if adjustment.client_identifier != self._client_identifier:
                raise PermissionError("feedback client does not match review binding")
            if adjustment.source_decision != identifier:
                raise ValueError("feedback source decision must match review case")
            if adjustment.target_type.endswith("_alias"):
                approval = next(
                    entry
                    for entry in reversed(case.history)
                    if entry.status == ReviewStatus.APPROVED
                )
                corrections = self._correction_map(approval.corrections)
                field = (
                    "business_action"
                    if adjustment.target_type == "action_alias"
                    else "business_object"
                )
                if corrections.get(field) != adjustment.target_identifier:
                    raise ValueError(
                        f"semantic alias target must match approved {field} correction"
                    )
                source_text = corrections.get("source_text", case.result.source_text)
                if adjustment.source_phrase.casefold() not in source_text.casefold():
                    raise ValueError(
                        "semantic alias source phrase must occur in the approved source text"
                    )
            sink.record_feedback(adjustment)
        self._audit("feedback.published", identifier, self._now())

    def _transition(
        self,
        identifier: str,
        status: ReviewStatus,
        reason: str,
        corrections: tuple[ReviewerCorrection, ...] = (),
    ) -> ReviewCase:
        current = self.get(identifier)
        if status != ReviewStatus.ARCHIVED and current.status != ReviewStatus.PENDING:
            raise ValueError("review case is already decided")
        timestamp = self._now()
        entry = ReviewHistoryEntry(
            current.revision + 1,
            status,
            self._principal.subject,
            timestamp,
            reason,
            corrections,
        )
        updated = replace(
            current,
            status=status,
            updated_at=timestamp,
            revision=current.revision + 1,
            history=current.history + (entry,),
        )
        self._repository.save(updated, current.revision)
        self._audit(f"review.{status.value.lower()}", identifier, timestamp)
        if self._decision_sink is not None and status in (
            ReviewStatus.APPROVED,
            ReviewStatus.REJECTED,
        ):
            self._decision_sink.record(updated.result)
        return updated

    def _audit(self, action: str, resource_identifier: str, occurred_at: str) -> None:
        if self._audit_sink is not None:
            self._audit_sink.emit(
                AuditEvent(
                    self._client_identifier,
                    self._principal.subject,
                    action,
                    resource_identifier,
                    occurred_at,
                    "succeeded",
                )
            )

    @staticmethod
    def _correction_map(
        corrections: tuple[ReviewerCorrection, ...],
    ) -> dict[str, str]:
        allowed = {
            "source_text",
            "domain",
            "journey",
            "business_action",
            "business_object",
            "expected_outcome",
        }
        values: dict[str, str] = {}
        for correction in corrections:
            if correction.field not in allowed:
                raise ValueError(f"unsupported reviewer correction: {correction.field}")
            if correction.field in values:
                raise ValueError(f"duplicate reviewer correction: {correction.field}")
            values[correction.field] = correction.corrected_value
        return values