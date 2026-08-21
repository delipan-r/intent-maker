from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterator

from itirf.contracts import _validate_client_identifier
from itirf.serialization import deserialize_artifact


class SqliteArtifactStore:
    def __init__(
        self,
        path: str | Path,
        client_identifier: str,
        configuration_digest: str,
        contract_version: str = "1.6.0",
    ) -> None:
        _validate_client_identifier(client_identifier, "artifact store client")
        if not configuration_digest.strip():
            raise ValueError("artifact store configuration digest is required")
        if not contract_version.strip():
            raise ValueError("artifact store contract version is required")
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._client_identifier = client_identifier
        self._configuration_digest = configuration_digest
        self._contract_version = contract_version
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS deployment (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    client_identifier TEXT NOT NULL,
                    configuration_digest TEXT NOT NULL,
                    contract_version TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS artifacts (
                    identifier TEXT PRIMARY KEY,
                    client_identifier TEXT NOT NULL,
                    configuration_digest TEXT NOT NULL,
                    artifact TEXT NOT NULL
                );
                """
            )
            binding = connection.execute(
                "SELECT client_identifier, configuration_digest, contract_version FROM deployment "
                "WHERE singleton = 1"
            ).fetchone()
            expected = (client_identifier, configuration_digest, contract_version)
            if binding is None:
                connection.execute(
                    "INSERT INTO deployment VALUES (1, ?, ?, ?)", expected
                )
            elif binding != expected:
                raise PermissionError("artifact store belongs to another deployment")
        try:
            self._path.chmod(0o600)
        except OSError:
            pass

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._path, timeout=10)
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            with connection:
                yield connection
        finally:
            connection.close()

    def _validate(self, serialized: str) -> None:
        try:
            artifact_type = json.loads(serialized).get("artifact_type")
        except (AttributeError, json.JSONDecodeError) as error:
            raise ValueError("artifact is not a valid envelope") from error
        if not isinstance(artifact_type, str) or not artifact_type.strip():
            raise ValueError("artifact type is required")
        deserialize_artifact(
            serialized,
            artifact_type,
            Any,
            self._client_identifier,
            self._configuration_digest,
            self._contract_version,
        )

    def save(self, identifier: str, serialized: str) -> None:
        _validate_client_identifier(identifier, "artifact identifier")
        self._validate(serialized)
        with self._connect() as connection:
            existing = connection.execute(
                "SELECT artifact FROM artifacts WHERE identifier = ? "
                "AND client_identifier = ? AND configuration_digest = ?",
                (
                    identifier,
                    self._client_identifier,
                    self._configuration_digest,
                ),
            ).fetchone()
            if existing is not None:
                if existing[0] != serialized:
                    raise ValueError(f"conflicting artifact ID: {identifier}")
                return
            connection.execute(
                "INSERT INTO artifacts VALUES (?, ?, ?, ?)",
                (
                    identifier,
                    self._client_identifier,
                    self._configuration_digest,
                    serialized,
                ),
            )

    def get(self, identifier: str) -> str:
        _validate_client_identifier(identifier, "artifact identifier")
        with self._connect() as connection:
            row = connection.execute(
                "SELECT artifact FROM artifacts WHERE identifier = ? "
                "AND client_identifier = ? AND configuration_digest = ?",
                (
                    identifier,
                    self._client_identifier,
                    self._configuration_digest,
                ),
            ).fetchone()
        if row is None:
            raise KeyError(f"unknown artifact: {identifier}")
        self._validate(row[0])
        return row[0]

    def list(self) -> tuple[str, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT identifier FROM artifacts WHERE client_identifier = ? "
                "AND configuration_digest = ? ORDER BY identifier",
                (self._client_identifier, self._configuration_digest),
            ).fetchall()
        return tuple(row[0] for row in rows)