from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Callable

from itirf.audit import AuditEvent, AuditSink
from itirf.configuration import load_domain_pack, load_framework_manifest
from itirf.contracts import ClientPrincipal, PackDraftStatus, authorize_principal
from itirf.evaluation import EvaluationReport, SemanticQualityGates, enforce_evaluation_gates
from itirf.onboarding import transition_pack_draft
from itirf.pack_builder import (
    InMemoryPackDraftRepository,
    PackDraftAggregate,
    compile_pack_definition,
)


class PrivatePackPublisher:
    def __init__(
        self,
        deployment_root: str | Path,
        repository: InMemoryPackDraftRepository,
        client_identifier: str,
        principal: ClientPrincipal,
        *,
        now: Callable[[], str] | None = None,
        audit_sink: AuditSink | None = None,
    ) -> None:
        authorize_principal(principal, client_identifier, "ontology-publisher")
        self._root = Path(deployment_root).resolve(strict=True)
        self._repository = repository
        self._client_identifier = client_identifier
        self._principal = principal
        self._now = now or (lambda: datetime.now(timezone.utc).isoformat())
        self._audit = audit_sink

    def publish(
        self,
        identifier: str,
        evaluation: EvaluationReport,
        *,
        gates: SemanticQualityGates = SemanticQualityGates(),
        checkpoint_digest: str,
    ) -> PackDraftAggregate:
        if len(checkpoint_digest) != 64 or any(
            character not in "0123456789abcdef" for character in checkpoint_digest
        ):
            raise ValueError("checkpoint digest must be a lowercase SHA-256 digest")
        enforce_evaluation_gates(evaluation, gates)
        current = self._repository.get(identifier)
        if current.draft.status != PackDraftStatus.VALIDATED or current.definition is None:
            raise ValueError("only a validated pack draft may be published")
        if len(current.approvals) != 2 or len(
            {approval.approver_subject for approval in current.approvals}
        ) != 2:
            raise ValueError("publication requires two distinct approvals")

        manifest_path = self._manifest_path()
        manifest = load_framework_manifest(manifest_path)
        if manifest.client_identifier != self._client_identifier:
            raise PermissionError("deployment manifest belongs to another client")
        original_manifest = manifest_path.read_bytes()
        definition = current.definition
        pack_root = (self._root / "domains" / definition.identifier).resolve()
        domains_root = (self._root / "domains").resolve(strict=True)
        if not pack_root.is_relative_to(domains_root):
            raise ValueError("private pack publication escapes domains root")
        pack_root.mkdir(parents=True, exist_ok=True)
        target = pack_root / definition.version
        staged_path: Path | None = None
        try:
            if target.exists():
                pack = load_domain_pack(target)
                expected = compile_pack_definition(
                    definition,
                    Path(tempfile.mkdtemp(prefix="itirf-verify-")),
                )
                if pack.content_digest != expected.content_digest:
                    raise ValueError("published pack version already exists with different content")
            else:
                staged_path = Path(tempfile.mkdtemp(prefix=".staging-", dir=pack_root))
                pack = compile_pack_definition(definition, staged_path)
                os.replace(staged_path, target)
                staged_path = None
            self._activate_manifest(manifest_path, definition.identifier, definition.version)
            published = replace(
                current,
                draft=transition_pack_draft(current.draft, PackDraftStatus.PUBLISHED),
            )
            try:
                self._repository.save(published, current.draft.revision)
            except Exception:
                self._replace_file(manifest_path, original_manifest)
                raise
            evidence = {
                "client_identifier": self._client_identifier,
                "draft_identifier": current.draft.identifier,
                "draft_revision": current.draft.revision,
                "draft_digest": current.draft.content_digest,
                "pack_identifier": pack.identifier,
                "pack_version": pack.version,
                "pack_digest": pack.content_digest,
                "approvers": sorted(item.approver_subject for item in current.approvals),
                "evaluation": asdict(evaluation),
                "checkpoint_digest": checkpoint_digest,
                "published_by": self._principal.subject,
                "published_at": self._now(),
            }
            evidence["evidence_digest"] = hashlib.sha256(
                json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            self._write_release_evidence(pack.identifier, pack.version, evidence)
            self._emit("private_pack.published", identifier, pack.content_digest)
            return published
        finally:
            if staged_path is not None:
                shutil.rmtree(staged_path, ignore_errors=True)

    def rollback(self, pack_identifier: str, version: str) -> None:
        target = self._root / "domains" / pack_identifier / version
        pack = load_domain_pack(target.resolve(strict=True))
        if pack.identifier != pack_identifier or pack.version != version:
            raise ValueError("rollback target does not match requested pack version")
        manifest_path = self._manifest_path()
        manifest = load_framework_manifest(manifest_path)
        if manifest.client_identifier != self._client_identifier:
            raise PermissionError("deployment manifest belongs to another client")
        self._activate_manifest(manifest_path, pack_identifier, version)
        self._emit("private_pack.rolled_back", pack_identifier, pack.content_digest)

    def _manifest_path(self) -> Path:
        path = (self._root / "frameworks" / "default" / "manifest.json").resolve(strict=True)
        if not path.is_relative_to(self._root):
            raise ValueError("framework manifest escapes deployment root")
        return path

    def _activate_manifest(self, path: Path, pack_identifier: str, version: str) -> None:
        value = json.loads(path.read_text(encoding="utf-8"))
        matches = [item for item in value["domain_packs"] if item["identifier"] == pack_identifier]
        if len(matches) != 1:
            raise ValueError("deployment manifest must reference the private pack exactly once")
        matches[0]["version"] = version
        encoded = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
        self._replace_file(path, encoded)
        load_framework_manifest(path)

    @staticmethod
    def _replace_file(path: Path, content: bytes) -> None:
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_bytes(content)
        os.replace(temporary, path)

    def _write_release_evidence(
        self, pack_identifier: str, version: str, value: dict[str, object]
    ) -> None:
        root = self._root / "releases" / "private-packs" / pack_identifier
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{version}.json"
        if path.exists():
            existing = json.loads(path.read_text(encoding="utf-8"))
            if existing != value:
                raise ValueError("release evidence already exists with different content")
            return
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, path)

    def _emit(self, action: str, resource: str, integrity_reference: str) -> None:
        if self._audit is not None:
            self._audit.emit(
                AuditEvent(
                    self._client_identifier,
                    self._principal.subject,
                    action,
                    resource,
                    self._now(),
                    "succeeded",
                    integrity_reference,
                )
            )