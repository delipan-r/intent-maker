from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
from typing import Any, Mapping


def _mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    return value


def _exact_fields(value: Mapping[str, Any], expected: set[str], name: str) -> None:
    if set(value) != expected:
        raise ValueError(f"{name} fields are invalid")


def _required_text(value: Mapping[str, Any], field: str) -> str:
    item = value.get(field)
    if not isinstance(item, str) or not item.strip():
        raise ValueError(f"release evidence {field} is required")
    return item


def _digest(value: Mapping[str, Any], field: str) -> str:
    item = _required_text(value, field)
    if len(item) != 64 or any(character not in "0123456789abcdef" for character in item):
        raise ValueError(f"release evidence {field} must be a SHA-256 digest")
    return item


def _required_true(value: Mapping[str, Any], field: str) -> None:
    if value.get(field) is not True:
        raise ValueError(f"release evidence {field} must be true")


def _timestamp(value: Mapping[str, Any], field: str) -> str:
    item = _required_text(value, field)
    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})",
        item,
    ):
        raise ValueError(
            f"release evidence {field} must be an RFC 3339 timestamp"
        )
    try:
        parsed = datetime.fromisoformat(item.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(
            f"release evidence {field} must be an RFC 3339 timestamp"
        ) from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(
            f"release evidence {field} must include a timezone offset"
        )
    return item


@dataclass(frozen=True)
class ProductionReleaseEvidence:
    client_identifier: str
    target_version: str
    storage_adapter: str
    security_reviewer: str
    security_report_digest: str
    canary_report_digest: str
    accepted_by: str


def validate_production_release_evidence(
    value: Mapping[str, Any],
    expected_client_identifier: str,
) -> ProductionReleaseEvidence:
    _exact_fields(
        value,
        {
            "schema_version",
            "client_identifier",
            "target_version",
            "production_storage",
            "canary",
            "client_acceptance",
            "security_review",
        },
        "release evidence",
    )
    if value.get("schema_version") != "1.0":
        raise ValueError("unsupported release evidence schema")
    client_identifier = _required_text(value, "client_identifier")
    if client_identifier != expected_client_identifier:
        raise PermissionError("release evidence belongs to another client")
    target_version = _required_text(value, "target_version")
    if target_version != "1.0.0":
        raise ValueError("production release evidence must target 1.0.0")

    storage = _mapping(value.get("production_storage"), "production_storage")
    _exact_fields(
        storage,
        {"adapter", "encryption_at_rest", "backup_restore_tested", "tested_at"},
        "production_storage",
    )
    storage_adapter = _required_text(storage, "adapter")
    _required_true(storage, "encryption_at_rest")
    _required_true(storage, "backup_restore_tested")
    _timestamp(storage, "tested_at")

    canary = _mapping(value.get("canary"), "canary")
    _exact_fields(
        canary,
        {"completed", "rollback_rehearsed", "completed_at", "report_digest"},
        "canary",
    )
    _required_true(canary, "completed")
    _required_true(canary, "rollback_rehearsed")
    _timestamp(canary, "completed_at")
    canary_digest = _digest(canary, "report_digest")

    acceptance = _mapping(value.get("client_acceptance"), "client_acceptance")
    _exact_fields(
        acceptance,
        {"accepted", "accepted_by", "accepted_at"},
        "client_acceptance",
    )
    _required_true(acceptance, "accepted")
    accepted_by = _required_text(acceptance, "accepted_by")
    _timestamp(acceptance, "accepted_at")

    security = _mapping(value.get("security_review"), "security_review")
    _exact_fields(
        security,
        {
            "completed",
            "independent",
            "reviewer",
            "completed_at",
            "report_digest",
            "unresolved_high",
            "unresolved_critical",
        },
        "security_review",
    )
    _required_true(security, "completed")
    _required_true(security, "independent")
    reviewer = _required_text(security, "reviewer")
    _timestamp(security, "completed_at")
    security_digest = _digest(security, "report_digest")
    if security.get("unresolved_high") != 0 or security.get("unresolved_critical") != 0:
        raise ValueError("production release has unresolved high or critical findings")

    return ProductionReleaseEvidence(
        client_identifier,
        target_version,
        storage_adapter,
        reviewer,
        security_digest,
        canary_digest,
        accepted_by,
    )