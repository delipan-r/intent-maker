from __future__ import annotations

import hashlib
from pathlib import Path

from itirf.adapters.review_repository import JsonReviewRepository
from itirf.artifact_store import SqliteArtifactStore
from itirf.audit import JsonAuditStore
from itirf.contracts import DeploymentBinding
from itirf.feedback import JsonFeedbackStore
from itirf.pack_builder import JsonPackDraftRepository
from itirf.sqlite_storage import SqliteClientStore


def _is_junction(path: Path) -> bool:
    is_junction = getattr(path, "is_junction", None)
    return bool(is_junction and is_junction())


class ClientStorageFactory:
    def __init__(self, data_root: str | Path, binding: DeploymentBinding) -> None:
        root = Path(data_root).resolve()
        root.mkdir(parents=True, exist_ok=True)
        root = root.resolve(strict=True)
        namespace_path = root / binding.storage_namespace
        if namespace_path.is_symlink():
            raise ValueError("client storage namespace cannot be a symlink")
        if _is_junction(namespace_path):
            raise ValueError("client storage namespace cannot be a junction")
        client_root = namespace_path.resolve()
        if not client_root.is_relative_to(root):
            raise ValueError("client storage escapes deployment data root")
        client_root.mkdir(parents=True, exist_ok=True)
        self._client_root = client_root.resolve(strict=True)
        if not self._client_root.is_relative_to(root):
            raise ValueError("client storage escapes deployment data root")
        try:
            self._client_root.chmod(0o700)
        except OSError:
            pass
        self._binding = binding

    @property
    def client_root(self) -> Path:
        return self._client_root

    def review_repository(self, contract_version: str = "1.6.0") -> JsonReviewRepository:
        return JsonReviewRepository(
            self._client_root / "reviews.json",
            self._binding.client_identifier,
            contract_version,
        )

    def feedback_store(self) -> JsonFeedbackStore:
        return JsonFeedbackStore(
            self._client_root / "feedback.json",
            self._binding.client_identifier,
        )

    def audit_store(self) -> JsonAuditStore:
        return JsonAuditStore(
            self._client_root / "audit.jsonl",
            self._binding.client_identifier,
        )

    def sqlite_store(self, contract_version: str = "1.6.0") -> SqliteClientStore:
        return SqliteClientStore(
            self._client_root / "client.sqlite3",
            self._binding.client_identifier,
            contract_version,
        )

    def artifact_store(
        self,
        configuration_digest: str,
        contract_version: str = "1.6.0",
    ) -> SqliteArtifactStore:
        legacy_path = self._client_root / "artifacts.sqlite3"
        if legacy_path.exists():
            try:
                return SqliteArtifactStore(
                    legacy_path,
                    self._binding.client_identifier,
                    configuration_digest,
                    contract_version,
                )
            except PermissionError as error:
                if str(error) != "artifact store belongs to another deployment":
                    raise
        digest_key = hashlib.sha256(configuration_digest.encode("utf-8")).hexdigest()
        return SqliteArtifactStore(
            self._client_root / f"artifacts-{digest_key}.sqlite3",
            self._binding.client_identifier,
            configuration_digest,
            contract_version,
        )

    def pack_draft_repository(self) -> JsonPackDraftRepository:
        return JsonPackDraftRepository(
            self._client_root / "pack-drafts.json",
            self._binding.client_identifier,
        )