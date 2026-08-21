from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from typing import Mapping, Protocol


@dataclass(frozen=True)
class ObservabilityEvent:
    name: str
    attributes: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("event name is required")
        values = (self.name,) + tuple(
            item for attribute in self.attributes for item in attribute
        )
        if any(any(ord(character) < 32 for character in value) for value in values):
            raise ValueError("event fields cannot contain control characters")
        forbidden = {"source_text", "authorization", "api_key", "entity_value"}
        if any(key.casefold() in forbidden for key, _ in self.attributes):
            raise ValueError("sensitive event attributes are not allowed")
        allowed = {
            "request_id",
            "correlation_id",
            "client_identifier",
            "error_type",
            "status",
        }
        if any(key.casefold() not in allowed for key, _ in self.attributes):
            raise ValueError("unsupported event attribute")


class EventSink(Protocol):
    def emit(self, event: ObservabilityEvent) -> None: ...


class InMemoryEventSink:
    def __init__(self) -> None:
        self._events: list[ObservabilityEvent] = []
        self._lock = RLock()

    def emit(self, event: ObservabilityEvent) -> None:
        with self._lock:
            self._events.append(event)

    def events(self) -> tuple[ObservabilityEvent, ...]:
        with self._lock:
            return tuple(self._events)


class ClientEventSink:
    def __init__(self, client_identifier: str, delegate: EventSink) -> None:
        if not client_identifier.strip():
            raise ValueError("event sink client identifier is required")
        self.client_identifier = client_identifier
        self._delegate = delegate

    def emit(self, event: ObservabilityEvent) -> None:
        clients = tuple(
            value
            for key, value in event.attributes
            if key.casefold() == "client_identifier"
        )
        if clients != (self.client_identifier,):
            raise PermissionError("event does not match sink client binding")
        self._delegate.emit(event)