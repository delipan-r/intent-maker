from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
import json
import os
from pathlib import Path

from itirf.contracts import ExtractedIntent, ResolutionCandidate


@dataclass(frozen=True)
class FeedbackAdjustment:
    identifier: str
    client_identifier: str
    target_type: str
    target_identifier: str
    value: float
    source_decision: str
    provenance: str
    source_phrase: str = ""

    def __post_init__(self) -> None:
        if not all(
            item.strip()
            for item in (
                self.identifier,
                self.client_identifier,
                self.target_type,
                self.target_identifier,
                self.source_decision,
                self.provenance,
            )
        ):
            raise ValueError("feedback identity and provenance are required")
        if self.target_type not in {
            "domain", "journey", "action_alias", "object_alias"
        }:
            raise ValueError(
                "feedback target_type must be domain, journey, action_alias, or object_alias"
            )
        if isinstance(self.value, bool) or not -1.0 <= self.value <= 1.0:
            raise ValueError("feedback value must be between -1 and 1")
        if self.target_type.endswith("_alias"):
            if not self.source_phrase.strip():
                raise ValueError("semantic alias feedback requires a source phrase")
            if self.value < 0.0:
                raise ValueError("semantic alias confidence must not be negative")


class InMemoryFeedbackStore:
    def __init__(self, client_identifier: str) -> None:
        if not client_identifier.strip():
            raise ValueError("feedback store client identifier is required")
        self._client_identifier = client_identifier
        self._adjustments: dict[str, FeedbackAdjustment] = {}
        self._lock = RLock()

    def record_feedback(self, adjustment: FeedbackAdjustment) -> None:
        if adjustment.client_identifier != self._client_identifier:
            raise PermissionError("feedback client does not match store binding")
        with self._lock:
            existing = self._adjustments.get(adjustment.identifier)
            if existing is not None and existing != adjustment:
                raise ValueError(f"conflicting feedback ID: {adjustment.identifier}")
            self._adjustments[adjustment.identifier] = adjustment

    def adjustments(self, intent: ExtractedIntent) -> tuple[FeedbackAdjustment, ...]:
        del intent
        with self._lock:
            return tuple(
                self._adjustments[key] for key in sorted(self._adjustments)
            )


class JsonFeedbackStore(InMemoryFeedbackStore):
    def __init__(self, path: str | Path, client_identifier: str) -> None:
        super().__init__(client_identifier)
        self._path = Path(path)
        if self._path.exists():
            try:
                values = json.loads(self._path.read_text(encoding="utf-8"))
                if not isinstance(values, list):
                    raise ValueError("feedback repository must contain an array")
                for value in values:
                    super().record_feedback(FeedbackAdjustment(**value))
            except (OSError, TypeError, ValueError, json.JSONDecodeError) as error:
                raise ValueError(f"corrupted feedback repository: {self._path}") from error

    def record_feedback(self, adjustment: FeedbackAdjustment) -> None:
        super().record_feedback(adjustment)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(self._path.suffix + ".tmp")
        from dataclasses import asdict

        temporary.write_text(
            json.dumps(
                [asdict(self._adjustments[key]) for key in sorted(self._adjustments)],
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        try:
            temporary.chmod(0o600)
        except OSError:
            pass
        os.replace(temporary, self._path)


def apply_feedback(
    candidates: tuple[ResolutionCandidate, ...],
    adjustments: tuple[FeedbackAdjustment, ...],
    target_type: str,
    minimum: float,
    maximum: float,
) -> tuple[ResolutionCandidate, ...]:
    by_target: dict[str, float] = {}
    for adjustment in adjustments:
        if adjustment.target_type == target_type:
            bounded = min(maximum, max(minimum, adjustment.value))
            by_target[adjustment.target_identifier] = (
                by_target.get(adjustment.target_identifier, 0.0) + bounded
            )
    adjusted = tuple(
        ResolutionCandidate(
            candidate.identifier,
            min(1.0, max(0.0, candidate.confidence + by_target.get(candidate.identifier, 0.0))),
            candidate.evidence,
            candidate.evidence_refs,
            candidate.priority,
        )
        for candidate in candidates
    )
    return tuple(
        sorted(
            adjusted,
            key=lambda candidate: (
                -candidate.confidence,
                -candidate.priority,
                candidate.identifier,
            ),
        )
    )