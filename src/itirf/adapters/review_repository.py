from __future__ import annotations

from threading import RLock
import os
from pathlib import Path

from itirf.contracts import ReviewCase, ReviewStatus
from itirf.ports.review import ReviewConflictError
from itirf.serialization import deserialize_review_case, serialize_artifact


class InMemoryReviewRepository:
    def __init__(self, client_identifier: str) -> None:
        if not client_identifier.strip():
            raise ValueError("review repository client identifier is required")
        self._client_identifier = client_identifier
        self._cases: dict[str, ReviewCase] = {}
        self._lock = RLock()

    def create(self, case: ReviewCase) -> None:
        self._verify_client(case)
        with self._lock:
            if case.identifier in self._cases:
                raise ReviewConflictError(f"duplicate review case: {case.identifier}")
            self._cases[case.identifier] = case

    def get(self, identifier: str) -> ReviewCase:
        with self._lock:
            try:
                return self._cases[identifier]
            except KeyError as error:
                raise KeyError(f"unknown review case: {identifier}") from error

    def list(self, status: ReviewStatus | None = None) -> tuple[ReviewCase, ...]:
        with self._lock:
            return tuple(
                case
                for case in sorted(self._cases.values(), key=lambda item: item.identifier)
                if status is None or case.status == status
            )

    def save(self, case: ReviewCase, expected_revision: int) -> None:
        self._verify_client(case)
        with self._lock:
            current = self.get(case.identifier)
            if current.revision != expected_revision:
                raise ReviewConflictError(
                    f"stale review revision: expected {expected_revision}, "
                    f"found {current.revision}"
                )
            if case.revision != expected_revision + 1:
                raise ReviewConflictError("saved review must increment revision once")
            self._cases[case.identifier] = case

    def _verify_client(self, case: ReviewCase) -> None:
        if case.client_identifier != self._client_identifier:
            raise PermissionError("review client does not match repository binding")


class JsonReviewRepository(InMemoryReviewRepository):
    def __init__(
        self,
        path: str | Path,
        client_identifier: str,
        contract_version: str = "1.6.0",
    ) -> None:
        super().__init__(client_identifier)
        self._path = Path(path)
        self._contract_version = contract_version
        if self._path.exists():
            try:
                stored = __import__("json").loads(self._path.read_text(encoding="utf-8"))
                if not isinstance(stored, list):
                    raise ValueError("review repository must contain an array")
                for serialized in stored:
                    case = deserialize_review_case(
                        serialized,
                        self._client_identifier,
                        expected_contract_version=self._contract_version,
                    )
                    super().create(case)
            except (OSError, ValueError, TypeError) as error:
                raise ValueError(f"corrupted review repository: {self._path}") from error

    def create(self, case: ReviewCase) -> None:
        super().create(case)
        self._flush()

    def save(self, case: ReviewCase, expected_revision: int) -> None:
        super().save(case, expected_revision)
        self._flush()

    def _flush(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(self._path.suffix + ".tmp")
        serialized = [
            serialize_artifact(
                case,
                "review_case",
                self._client_identifier,
                contract_version=self._contract_version,
            )
            for case in self.list()
        ]
        temporary.write_text(
            __import__("json").dumps(serialized, sort_keys=True), encoding="utf-8"
        )
        try:
            temporary.chmod(0o600)
        except OSError:
            pass
        os.replace(temporary, self._path)