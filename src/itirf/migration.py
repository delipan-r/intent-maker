from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any
from uuid import uuid4

from itirf.audit import AuditEvent
from itirf.contracts import ClientPrincipal, DeploymentBinding, authorize_principal
from itirf.feedback import FeedbackAdjustment
from itirf.serialization import (
    deserialize_artifact,
    deserialize_review_case,
    migrate_artifact,
)
from itirf.storage import ClientStorageFactory, _is_junction


def _sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


class ClientMigrationManager:
    def __init__(
        self,
        data_root: str | Path,
        binding: DeploymentBinding,
        configuration_digest: str,
        contract_version: str,
        principal: ClientPrincipal,
    ) -> None:
        authorize_principal(principal, binding.client_identifier, "migration-admin")
        if not configuration_digest.strip():
            raise ValueError("migration configuration digest is required")
        self._storage = ClientStorageFactory(data_root, binding)
        self._client = binding.client_identifier
        self._configuration = configuration_digest
        self._contract_version = contract_version
        self._principal = principal

    def _contained(self, path: str | Path) -> Path:
        candidate = Path(os.path.abspath(path))
        client_root = self._storage.client_root.resolve(strict=True)
        current = candidate
        while True:
            if current.is_symlink():
                raise ValueError("migration path cannot contain symlinks")
            if _is_junction(current):
                raise ValueError("migration path cannot contain junctions")
            if current.resolve() == client_root:
                break
            parent = current.parent
            if parent == current:
                raise ValueError("migration path escapes client storage namespace")
            current = parent
        resolved = candidate.resolve()
        if not resolved.is_relative_to(client_root):
            raise ValueError("migration path escapes client storage namespace")
        return resolved

    def _write(self, path: Path, value: bytes) -> None:
        path = self._contained(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path = self._contained(path)
        parent = path.parent.resolve(strict=True)
        temporary = path.with_suffix(path.suffix + f".tmp-{uuid4().hex}")
        temporary = self._contained(temporary)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        descriptor = os.open(temporary, flags, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        self._contained(temporary)
        if path.parent.resolve(strict=True) != parent:
            temporary.unlink(missing_ok=True)
            raise ValueError("migration destination changed during write")
        os.replace(temporary, path)
        self._contained(path)

    def _migrate_value(self, kind: str, value: Any) -> Any:
        if kind in {"reviews", "artifacts"}:
            if not isinstance(value, str):
                raise ValueError("artifact migration entries must be strings")
            migrated = migrate_artifact(
                value,
                self._client,
                configuration_digest=self._configuration,
            )
            if kind == "reviews":
                deserialize_review_case(
                    migrated,
                    self._client,
                    self._configuration,
                    self._contract_version,
                )
            else:
                artifact_type = json.loads(migrated).get("artifact_type")
                if not isinstance(artifact_type, str):
                    raise ValueError("artifact type is required")
                deserialize_artifact(
                    migrated,
                    artifact_type,
                    Any,
                    self._client,
                    self._configuration,
                    self._contract_version,
                )
            return migrated
        if not isinstance(value, dict):
            raise ValueError("feedback migration entries must be objects")
        existing_client = value.get("client_identifier")
        if existing_client and existing_client != self._client:
            raise PermissionError("feedback belongs to another client")
        migrated_feedback = dict(value)
        migrated_feedback["client_identifier"] = self._client
        return asdict(FeedbackAdjustment(**migrated_feedback))

    def migrate(
        self,
        kind: str,
        source: str | Path,
        destination: str | Path,
        *,
        apply: bool = False,
        canary: bool = False,
    ) -> dict[str, Any]:
        if kind not in {"reviews", "feedback", "artifacts"}:
            raise ValueError("unsupported migration kind")
        destination_path = self._contained(destination)
        source_bytes = Path(source).read_bytes()
        values = json.loads(source_bytes)
        if not isinstance(values, list):
            raise ValueError("migration source must contain an array")
        migrated: list[Any] = []
        quarantined: list[Any] = []
        for value in values:
            try:
                migrated.append(self._migrate_value(kind, value))
            except (KeyError, PermissionError, TypeError, ValueError):
                quarantined.append(value)
        source_digest = _sha256(source_bytes)
        report: dict[str, Any] = {
            "applied": False,
            "canary": canary,
            "client_identifier": self._client,
            "kind": kind,
            "operator": self._principal.subject,
            "record_count": len(migrated),
            "quarantine_count": len(quarantined),
            "source_sha256": source_digest,
        }
        if not apply:
            return self._finalize_report(report)

        backup_directory = self._storage.client_root / "migration-backups"
        source_backup = backup_directory / f"source-{source_digest}.bak"
        self._write(source_backup, source_bytes)
        report["source_backup"] = str(source_backup.relative_to(self._storage.client_root))
        report["source_backup_sha256"] = source_digest
        if quarantined:
            quarantine_path = (
                self._storage.client_root / "quarantine" / f"{source_digest}.json"
            )
            self._write(
                quarantine_path,
                json.dumps(quarantined, sort_keys=True).encode("utf-8"),
            )
            report["quarantine"] = str(
                quarantine_path.relative_to(self._storage.client_root)
            )
            report["blocked"] = True
            report = self._finalize_report(report)
            self._persist_report(report)
            self._audit("migration.quarantined", destination_path.name, report)
            return report

        target = destination_path
        if canary:
            target = self._storage.client_root / "canary" / destination_path.name
        target = self._contained(target)
        previous_backup = None
        previous_digest = None
        if target.exists():
            previous = target.read_bytes()
            previous_digest = _sha256(previous)
            previous_backup = backup_directory / f"destination-{previous_digest}.bak"
            self._write(previous_backup, previous)
        migrated_bytes = json.dumps(migrated, sort_keys=True).encode("utf-8")
        self._write(target, migrated_bytes)
        report.update(
            {
                "applied": True,
                "destination": str(target.relative_to(self._storage.client_root)),
                "destination_sha256": _sha256(migrated_bytes),
                "previous_backup": (
                    str(previous_backup.relative_to(self._storage.client_root))
                    if previous_backup
                    else None
                ),
                "previous_backup_sha256": previous_digest,
            }
        )
        report = self._finalize_report(report)
        self._persist_report(report)
        self._audit("migration.canary" if canary else "migration.applied", target.name, report)
        return report

    def rollback(self, report_path: str | Path) -> dict[str, Any]:
        path = self._contained(report_path)
        if path.parent != self._storage.client_root / "migrations":
            raise ValueError("rollback report must come from the migration report store")
        report = json.loads(path.read_text(encoding="utf-8"))
        if report.get("client_identifier") != self._client or not report.get("applied"):
            raise PermissionError("migration report is not rollback eligible")
        expected_report = dict(report)
        report_digest = expected_report.pop("report_digest", None)
        if report_digest != self._report_digest(expected_report):
            raise ValueError("migration report integrity validation failed")
        destination = self._contained(
            self._storage.client_root / report["destination"]
        )
        if not destination.exists() or _sha256(destination.read_bytes()) != report["destination_sha256"]:
            raise ValueError("migration destination changed after apply")
        backup_name = report.get("previous_backup")
        if backup_name:
            backup = self._contained(self._storage.client_root / backup_name)
            backup_bytes = backup.read_bytes()
            if _sha256(backup_bytes) != report["previous_backup_sha256"]:
                raise ValueError("migration backup integrity validation failed")
            self._write(destination, backup_bytes)
        else:
            destination.unlink()
        result = {
            "client_identifier": self._client,
            "operator": self._principal.subject,
            "report_digest": report_digest,
            "rolled_back": True,
        }
        self._audit("migration.rolled_back", destination.name, result)
        return result

    @staticmethod
    def _report_digest(report: dict[str, Any]) -> str:
        return _sha256(
            json.dumps(report, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )

    def _finalize_report(self, report: dict[str, Any]) -> dict[str, Any]:
        report["report_digest"] = self._report_digest(report)
        return report

    def _persist_report(self, report: dict[str, Any]) -> Path:
        path = self._storage.client_root / "migrations" / (
            report["report_digest"] + ".json"
        )
        self._write(path, json.dumps(report, sort_keys=True).encode("utf-8"))
        return path

    def _audit(self, action: str, resource: str, report: dict[str, Any]) -> None:
        self._storage.sqlite_store(self._contract_version).emit(
            AuditEvent(
                self._client,
                self._principal.subject,
                action,
                resource,
                datetime.now(timezone.utc).isoformat(),
                "succeeded",
                report["report_digest"],
            )
        )