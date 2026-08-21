from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, replace
import json
from pathlib import Path
import sqlite3
from typing import Iterator

from itirf.audit import AuditEvent, _digest
from itirf.contracts import ExtractedIntent, ReviewCase, ReviewStatus
from itirf.feedback import FeedbackAdjustment
from itirf.ports.review import ReviewConflictError
from itirf.serialization import deserialize_review_case, serialize_artifact


class SqliteClientStore:
    def __init__(
        self,
        path: str | Path,
        client_identifier: str,
        contract_version: str = "1.6.0",
    ) -> None:
        if not client_identifier.strip():
            raise ValueError("SQLite store client identifier is required")
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._client_identifier = client_identifier
        self._contract_version = contract_version
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS deployment (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    client_identifier TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reviews (
                    identifier TEXT PRIMARY KEY,
                    client_identifier TEXT NOT NULL,
                    status TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    artifact TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS feedback (
                    identifier TEXT PRIMARY KEY,
                    client_identifier TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_identifier TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    event_digest TEXT NOT NULL
                );
                """
            )
            row = connection.execute(
                "SELECT client_identifier FROM deployment WHERE singleton = 1"
            ).fetchone()
            if row is None:
                connection.execute(
                    "INSERT INTO deployment VALUES (1, ?)", (client_identifier,)
                )
            elif row[0] != client_identifier:
                raise PermissionError("SQLite store belongs to another client")
        self._verify_audit_chain()
        try:
            self._path.chmod(0o600)
        except OSError:
            pass

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._path, timeout=10)
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                yield connection
        finally:
            connection.close()

    def _verify_client(self, value: str, resource: str) -> None:
        if value != self._client_identifier:
            raise PermissionError(f"{resource} does not match store binding")

    def create(self, case: ReviewCase) -> None:
        self._verify_client(case.client_identifier, "review client")
        artifact = serialize_artifact(case, "review_case", self._client_identifier)
        try:
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO reviews VALUES (?, ?, ?, ?, ?)",
                    (
                        case.identifier,
                        self._client_identifier,
                        case.status.value,
                        case.revision,
                        artifact,
                    ),
                )
        except sqlite3.IntegrityError as error:
            raise ReviewConflictError(
                f"duplicate review case: {case.identifier}"
            ) from error

    def get(self, identifier: str) -> ReviewCase:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT artifact FROM reviews "
                "WHERE identifier = ? AND client_identifier = ?",
                (identifier, self._client_identifier),
            ).fetchone()
        if row is None:
            raise KeyError(f"unknown review case: {identifier}")
        return deserialize_review_case(
            row[0],
            self._client_identifier,
            expected_contract_version=self._contract_version,
        )

    def list(self, status: ReviewStatus | None = None) -> tuple[ReviewCase, ...]:
        query = "SELECT artifact FROM reviews WHERE client_identifier = ?"
        parameters: tuple[str, ...] = (self._client_identifier,)
        if status is not None:
            query += " AND status = ?"
            parameters += (status.value,)
        query += " ORDER BY identifier"
        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return tuple(
            deserialize_review_case(
                row[0],
                self._client_identifier,
                expected_contract_version=self._contract_version,
            )
            for row in rows
        )

    def save(self, case: ReviewCase, expected_revision: int) -> None:
        self._verify_client(case.client_identifier, "review client")
        if case.revision != expected_revision + 1:
            raise ReviewConflictError("saved review must increment revision once")
        artifact = serialize_artifact(case, "review_case", self._client_identifier)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                "UPDATE reviews SET status = ?, revision = ?, artifact = ? "
                "WHERE identifier = ? AND client_identifier = ? AND revision = ?",
                (
                    case.status.value,
                    case.revision,
                    artifact,
                    case.identifier,
                    self._client_identifier,
                    expected_revision,
                ),
            )
            if cursor.rowcount != 1:
                row = connection.execute(
                    "SELECT revision FROM reviews WHERE identifier = ? "
                    "AND client_identifier = ?",
                    (case.identifier, self._client_identifier),
                ).fetchone()
                if row is None:
                    raise KeyError(f"unknown review case: {case.identifier}")
                raise ReviewConflictError(
                    f"stale review revision: expected {expected_revision}, found {row[0]}"
                )

    def record_feedback(self, adjustment: FeedbackAdjustment) -> None:
        self._verify_client(adjustment.client_identifier, "feedback client")
        payload = json.dumps(asdict(adjustment), sort_keys=True)
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM feedback WHERE identifier = ? "
                "AND client_identifier = ?",
                (adjustment.identifier, self._client_identifier),
            ).fetchone()
            if row is not None:
                if row[0] != payload:
                    raise ValueError(
                        f"conflicting feedback ID: {adjustment.identifier}"
                    )
                return
            connection.execute(
                "INSERT INTO feedback VALUES (?, ?, ?)",
                (adjustment.identifier, self._client_identifier, payload),
            )

    def adjustments(self, intent: ExtractedIntent) -> tuple[FeedbackAdjustment, ...]:
        del intent
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT payload FROM feedback WHERE client_identifier = ? "
                "ORDER BY identifier",
                (self._client_identifier,),
            ).fetchall()
        return tuple(FeedbackAdjustment(**json.loads(row[0])) for row in rows)

    def emit(self, event: AuditEvent) -> None:
        self._verify_client(event.client_identifier, "audit event")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT event_digest FROM audit WHERE client_identifier = ? "
                "ORDER BY sequence DESC LIMIT 1",
                (self._client_identifier,),
            ).fetchone()
            previous = row[0] if row else ""
            chained = replace(event, previous_digest=previous, event_digest="")
            chained = replace(chained, event_digest=_digest(chained))
            connection.execute(
                "INSERT INTO audit (client_identifier, payload, event_digest) "
                "VALUES (?, ?, ?)",
                (
                    self._client_identifier,
                    json.dumps(asdict(chained), sort_keys=True),
                    chained.event_digest,
                ),
            )

    def events(self) -> tuple[AuditEvent, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT payload FROM audit WHERE client_identifier = ? "
                "ORDER BY sequence",
                (self._client_identifier,),
            ).fetchall()
        return tuple(AuditEvent(**json.loads(row[0])) for row in rows)

    def _verify_audit_chain(self) -> None:
        previous = ""
        for event in self.events():
            if event.previous_digest != previous or event.event_digest != _digest(event):
                raise ValueError("audit log integrity validation failed")
            previous = event.event_digest