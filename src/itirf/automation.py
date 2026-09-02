from __future__ import annotations

from dataclasses import dataclass

from itirf.contracts import StructuredIntent
from itirf.serialization import artifact_payload_digest


AUTOMATION_BRIEF_VERSION = "1.0.0"


@dataclass(frozen=True)
class AutomationStep:
    action: str
    target: str | None = None


@dataclass(frozen=True)
class AutomationEntity:
    name: str
    value: str
    entity_type: str | None = None


@dataclass(frozen=True)
class AutomationBrief:
    schema_version: str
    source_artifact_identifier: str
    source_integrity_digest: str
    contract_version: str
    configuration_digest: str
    domain: str | None
    journey: str | None
    steps: tuple[AutomationStep, ...] = ()
    entities: tuple[AutomationEntity, ...] = ()
    preconditions: tuple[str, ...] = ()
    expected_results: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


def create_automation_brief(
    value: StructuredIntent,
    source_artifact_identifier: str,
    *,
    redact_entity_values: bool = False,
) -> AutomationBrief:
    if not value.eligible_for_automation:
        raise ValueError("structured intent is not eligible for automation")
    if value.metadata is None:
        raise ValueError("structured intent metadata is required")
    if not source_artifact_identifier.strip():
        raise ValueError("source artifact identifier is required")

    return AutomationBrief(
        schema_version=AUTOMATION_BRIEF_VERSION,
        source_artifact_identifier=source_artifact_identifier,
        source_integrity_digest=artifact_payload_digest(value),
        contract_version=value.metadata.contract_version,
        configuration_digest=value.metadata.configuration_digest,
        domain=value.domain,
        journey=value.journey,
        steps=tuple(AutomationStep(step.intent, step.target) for step in value.steps),
        entities=tuple(
            AutomationEntity(
                entity.name,
                "[REDACTED]" if redact_entity_values else entity.value,
                entity.entity_type,
            )
            for entity in value.entities
        ),
        preconditions=tuple(item.description for item in value.preconditions),
        expected_results=tuple(item.description for item in value.expected_results),
        warnings=value.warnings,
    )