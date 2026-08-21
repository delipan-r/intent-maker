from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import hashlib
import json
from pathlib import Path
from threading import RLock
from typing import Protocol


@dataclass(frozen=True)
class AuditEvent:
    client_identifier: str
    subject: str
    action: str
    resource_identifier: str
    occurred_at: str
    outcome: str
    integrity_reference: str = ""
    previous_digest: str = ""
    event_digest: str = ""

    def __post_init__(self) -> None:
        required = (
            self.client_identifier,
            self.subject,
            self.action,
            self.resource_identifier,
            self.occurred_at,
            self.outcome,
        )
        if not all(value.strip() for value in required):
            raise ValueError("audit identity fields are required")
        if self.outcome not in {"succeeded", "denied", "failed"}:
            raise ValueError("unsupported audit outcome")
        if any(any(ord(character) < 32 for character in value) for value in required):
            raise ValueError("audit fields cannot contain control characters")


def _digest(event: AuditEvent) -> str:
    value = asdict(event)
    value.pop("event_digest")
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


class AuditSink(Protocol):
    def emit(self, event: AuditEvent) -> None: ...


class InMemoryAuditStore:
    def __init__(self, client_identifier: str) -> None:
        if not client_identifier.strip():
            raise ValueError("audit store client identifier is required")
        self._client_identifier = client_identifier
        self._events: list[AuditEvent] = []
        self._lock = RLock()

    def emit(self, event: AuditEvent) -> None:
        if event.client_identifier != self._client_identifier:
            raise PermissionError("audit event does not match store binding")
        with self._lock:
            previous = self._events[-1].event_digest if self._events else ""
            chained = replace(event, previous_digest=previous, event_digest="")
            chained = replace(chained, event_digest=_digest(chained))
            self._events.append(chained)

    def events(self) -> tuple[AuditEvent, ...]:
        with self._lock:
            return tuple(self._events)


class JsonAuditStore(InMemoryAuditStore):
    def __init__(self, path: str | Path, client_identifier: str) -> None:
        super().__init__(client_identifier)
        self._path = Path(path)
        if self._path.exists():
            previous = ""
            for line in self._path.read_text(encoding="utf-8").splitlines():
                event = AuditEvent(**json.loads(line))
                if event.client_identifier != client_identifier:
                    raise PermissionError("audit log belongs to another client")
                if event.previous_digest != previous or event.event_digest != _digest(event):
                    raise ValueError("audit log integrity validation failed")
                self._events.append(event)
                previous = event.event_digest

    def emit(self, event: AuditEvent) -> None:
        super().emit(event)
        persisted = self._events[-1]
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(asdict(persisted), sort_keys=True) + "\n")
        try:
            self._path.chmod(0o600)
        except OSError:
            pass