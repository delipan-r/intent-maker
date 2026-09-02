from __future__ import annotations

import hashlib
import json
import re
import types
import warnings
from dataclasses import asdict, dataclass, fields, is_dataclass
from enum import Enum
from typing import Any, Mapping, get_args, get_origin, get_type_hints

from itirf.contracts import Phase2Handoff, ReviewCase, StructuredIntent


ARTIFACT_VERSION = "1.8.0"


@dataclass(frozen=True)
class ArtifactEnvelope:
    artifact_type: str
    artifact_version: str
    client_identifier: str
    contract_version: str
    configuration_digest: str
    payload: Mapping[str, Any]
    integrity_digest: str


def _primitive(value: Any, redact: bool = False) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        result = {}
        for item in fields(value):
            field_value = getattr(value, item.name)
            if redact and item.name in {"source_text", "value"}:
                result[item.name] = "[REDACTED]"
            else:
                result[item.name] = _primitive(field_value, redact)
        return result
    if isinstance(value, Mapping):
        return {str(key): _primitive(item, redact) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_primitive(item, redact) for item in value]
    return value


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def artifact_payload_digest(value: Any, redact: bool = False) -> str:
    payload = _primitive(value, redact)
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def serialize_artifact(
    value: Any,
    artifact_type: str,
    client_identifier: str,
    contract_version: str = "1.6.0",
    configuration_digest: str = "",
    redact: bool = False,
) -> str:
    if not client_identifier.strip():
        raise ValueError("artifact client identifier is required")
    payload = _primitive(value, redact)
    digest = artifact_payload_digest(value, redact)
    envelope = {
        "artifact_type": artifact_type,
        "artifact_version": ARTIFACT_VERSION,
        "client_identifier": client_identifier,
        "contract_version": contract_version,
        "configuration_digest": configuration_digest,
        "payload": payload,
        "integrity_digest": digest,
    }
    return _canonical(envelope)


def serialize_structured_intent(value: StructuredIntent, redact: bool = False) -> str:
    metadata = value.metadata
    if metadata is None or not metadata.client_identifier:
        raise ValueError("structured intent requires client-bound metadata")
    return serialize_artifact(
        value,
        "structured_intent",
        metadata.client_identifier,
        metadata.contract_version if metadata else "1.6.0",
        metadata.configuration_digest if metadata else "",
        redact,
    )


def serialize_phase2_handoff(
    value: Phase2Handoff,
    client_identifier: str,
    configuration_digest: str = "",
) -> str:
    warnings.warn(
        "serialize_phase2_handoff() is deprecated; export structured-intent JSON instead",
        DeprecationWarning,
        stacklevel=2,
    )
    if not value.eligible:
        raise ValueError("only eligible Phase 2 handoffs can be serialized")
    return serialize_artifact(
        value,
        "phase2_handoff",
        client_identifier,
        value.contract_version,
        configuration_digest,
    )


def deserialize_artifact(
    serialized: str,
    expected_type: str,
    target_type: type[Any],
    expected_client_identifier: str,
    expected_configuration_digest: str | None = None,
    expected_contract_version: str | None = None,
) -> Any:
    if not expected_client_identifier.strip():
        raise ValueError("expected artifact client identifier is required")
    try:
        envelope = json.loads(serialized)
    except json.JSONDecodeError as error:
        raise ValueError("artifact is not valid JSON") from error
    required = {
        "artifact_type",
        "artifact_version",
        "client_identifier",
        "contract_version",
        "configuration_digest",
        "payload",
        "integrity_digest",
    }
    if not isinstance(envelope, dict) or set(envelope) != required:
        raise ValueError("artifact envelope fields are invalid")
    if envelope["artifact_type"] != expected_type:
        raise ValueError(f"unexpected artifact type: {envelope['artifact_type']}")
    if envelope["artifact_version"] != ARTIFACT_VERSION:
        raise ValueError(f"unsupported artifact version: {envelope['artifact_version']}")
    contract_version = envelope["contract_version"]
    if not isinstance(contract_version, str) or not re.fullmatch(
        r"[0-9]+\.[0-9]+\.[0-9]+", contract_version
    ):
        raise ValueError("artifact contract version is invalid")
    if envelope["client_identifier"] != expected_client_identifier:
        raise PermissionError("artifact client does not match deployment binding")
    if (
        expected_configuration_digest is not None
        and envelope["configuration_digest"] != expected_configuration_digest
    ):
        raise PermissionError("artifact configuration does not match deployment binding")
    if (
        expected_contract_version is not None
        and contract_version != expected_contract_version
    ):
        raise PermissionError("artifact contract does not match deployment binding")
    actual = hashlib.sha256(_canonical(envelope["payload"]).encode("utf-8")).hexdigest()
    if actual != envelope["integrity_digest"]:
        raise ValueError("artifact integrity digest does not match")
    return _decode(envelope["payload"], target_type)


def _decode(value: Any, target_type: Any) -> Any:
    if target_type is Any:
        return value
    origin = get_origin(target_type)
    args = get_args(target_type)
    if origin in (types.UnionType, __import__("typing").Union):
        if value is None and type(None) in args:
            return None
        for option in args:
            if option is type(None):
                continue
            try:
                return _decode(value, option)
            except (TypeError, ValueError, KeyError):
                pass
        raise ValueError(f"value does not match {target_type}")
    if origin is tuple:
        item_type = args[0] if args else Any
        return tuple(_decode(item, item_type) for item in value)
    if origin in (dict, Mapping):
        key_type, value_type = args or (str, Any)
        return {
            _decode(key, key_type): _decode(item, value_type)
            for key, item in value.items()
        }
    if isinstance(target_type, type) and issubclass(target_type, Enum):
        return target_type(value)
    if isinstance(target_type, type) and is_dataclass(target_type):
        if not isinstance(value, dict):
            raise TypeError("dataclass payload must be an object")
        hints = get_type_hints(target_type)
        allowed = {item.name for item in fields(target_type)}
        if set(value) - allowed:
            raise ValueError(f"unknown fields for {target_type.__name__}")
        return target_type(
            **{
                name: _decode(item, hints[name])
                for name, item in value.items()
            }
        )
    if target_type in (str, int, float, bool):
        if not isinstance(value, target_type):
            raise TypeError(f"expected {target_type.__name__}")
    return value


def deserialize_review_case(
    serialized: str,
    expected_client_identifier: str,
    expected_configuration_digest: str | None = None,
    expected_contract_version: str | None = None,
) -> ReviewCase:
    return deserialize_artifact(
        serialized,
        "review_case",
        ReviewCase,
        expected_client_identifier,
        expected_configuration_digest,
        expected_contract_version,
    )


def deserialize_structured_intent(
    serialized: str,
    expected_client_identifier: str,
    expected_configuration_digest: str | None = None,
    expected_contract_version: str | None = None,
) -> StructuredIntent:
    return deserialize_artifact(
        serialized,
        "structured_intent",
        StructuredIntent,
        expected_client_identifier,
        expected_configuration_digest,
        expected_contract_version,
    )


def migrate_artifact(
    serialized: str,
    client_identifier: str,
    target_version: str = ARTIFACT_VERSION,
    configuration_digest: str | None = None,
) -> str:
    if not client_identifier.strip():
        raise ValueError("migration client identifier is required")
    data = json.loads(serialized)
    if target_version != ARTIFACT_VERSION:
        raise ValueError(f"unsupported migration target: {target_version}")
    source_version = data.get("artifact_version", "1.6.0")
    if source_version not in {"1.6.0", "1.7.0", ARTIFACT_VERSION}:
        raise ValueError(f"unsupported source artifact version: {source_version}")
    data["artifact_version"] = ARTIFACT_VERSION
    existing_client = data.get("client_identifier")
    if existing_client and existing_client != client_identifier:
        raise PermissionError("artifact client does not match migration target")
    data["client_identifier"] = client_identifier
    existing_configuration = data.get("configuration_digest", "")
    if (
        configuration_digest is not None
        and existing_configuration
        and existing_configuration != configuration_digest
    ):
        raise PermissionError("artifact configuration does not match migration target")
    if configuration_digest is not None:
        data["configuration_digest"] = configuration_digest
    if "payload" not in data:
        raise ValueError("artifact payload is required")
    payload = data["payload"]
    if not isinstance(payload, dict):
        raise ValueError("artifact payload must be an object")
    if data.get("artifact_type") == "review_case":
        payload_client = payload.get("client_identifier")
        if payload_client and payload_client != client_identifier:
            raise PermissionError("review payload belongs to another client")
        payload["client_identifier"] = client_identifier
    if data.get("artifact_type") == "structured_intent":
        metadata = payload.get("metadata")
        if isinstance(metadata, dict):
            metadata_client = metadata.get("client_identifier")
            if metadata_client and metadata_client != client_identifier:
                raise PermissionError("intent payload belongs to another client")
            metadata["client_identifier"] = client_identifier
    data["integrity_digest"] = hashlib.sha256(
        _canonical(payload).encode("utf-8")
    ).hexdigest()
    return _canonical(data)


def semantic_diff(left: Any, right: Any) -> tuple[str, ...]:
    differences: list[str] = []

    def compare(path: str, first: Any, second: Any) -> None:
        if isinstance(first, dict) and isinstance(second, dict):
            for key in sorted(set(first) | set(second)):
                compare(f"{path}.{key}" if path else key, first.get(key), second.get(key))
        elif isinstance(first, list) and isinstance(second, list):
            for index in range(max(len(first), len(second))):
                compare(
                    f"{path}[{index}]",
                    first[index] if index < len(first) else None,
                    second[index] if index < len(second) else None,
                )
        elif first != second:
            differences.append(path)

    compare("", _primitive(left), _primitive(right))
    return tuple(differences)