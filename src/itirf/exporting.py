from __future__ import annotations

from datetime import datetime, timezone
import hashlib

from itirf.artifact_store import SqliteArtifactStore
from itirf.audit import AuditEvent, AuditSink
from itirf.contracts import (
    ClientPrincipal,
    Phase2Handoff,
    StructuredIntent,
    authorize_principal,
)
from itirf.serialization import serialize_phase2_handoff, serialize_structured_intent


class ArtifactExportService:
    def __init__(
        self,
        client_identifier: str,
        configuration_digest: str,
        principal: ClientPrincipal,
        store: SqliteArtifactStore,
        audit_sink: AuditSink | None = None,
    ) -> None:
        authorize_principal(principal, client_identifier, "exporter")
        if not configuration_digest.strip():
            raise ValueError("export configuration digest is required")
        self._client = client_identifier
        self._configuration = configuration_digest
        self._principal = principal
        self._store = store
        self._audit_sink = audit_sink

    def export_structured_intent(
        self, identifier: str, value: StructuredIntent
    ) -> str:
        if value.metadata is None:
            raise ValueError("structured intent metadata is required for export")
        if value.metadata.client_identifier != self._client:
            raise PermissionError("structured intent belongs to another client")
        if value.metadata.configuration_digest != self._configuration:
            raise PermissionError("structured intent belongs to another configuration")
        serialized = serialize_structured_intent(value)
        self._save(identifier, serialized, "export.structured_intent")
        return serialized

    def export_phase2_handoff(self, identifier: str, value: Phase2Handoff) -> str:
        serialized = serialize_phase2_handoff(
            value,
            self._client,
            self._configuration,
        )
        self._save(identifier, serialized, "export.phase2_handoff")
        return serialized

    def get(self, identifier: str) -> str:
        return self._store.get(identifier)

    def _save(self, identifier: str, serialized: str, action: str) -> None:
        self._store.save(identifier, serialized)
        if self._audit_sink is not None:
            self._audit_sink.emit(
                AuditEvent(
                    self._client,
                    self._principal.subject,
                    action,
                    identifier,
                    datetime.now(timezone.utc).isoformat(),
                    "succeeded",
                    hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
                )
            )