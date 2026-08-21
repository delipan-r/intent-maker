from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from itirf.benchmark import benchmark_framework
from itirf.composition import (
    DomainPackRegistry,
    PolicyRegistry,
    compile_runtime_bundle,
    ontology_provider_configuration,
)
from itirf.configuration import load_domain_pack, load_framework_manifest, load_policy_pack
from itirf.audit import AuditEvent
from itirf.contracts import (
    ClientPrincipal,
    ConversionStatus,
    DeploymentBinding,
    ExtractedIntent,
)
from itirf.evaluation import EvaluationCase, EvaluationReport, evaluate_framework
from itirf.ingestion import SourceIngestionService
from itirf.pack_builder import (
    OntologyReviewService,
    definition_from_domain_pack,
    pack_definition_from_mapping,
)
from itirf.pack_publisher import PrivatePackPublisher
from itirf.framework import IntentFrameworkBuilder
from itirf.governance import validate_production_release_evidence
from itirf.ports import ProviderCapabilities
from itirf.serialization import (
    deserialize_artifact,
    semantic_diff,
)
from itirf.migration import ClientMigrationManager
from itirf.storage import ClientStorageFactory
from itirf.adapters import create_default_provider_registry, ontology_proposals_from_mapping


ROOT = Path(__file__).resolve().parents[2]


class _FixtureProvider:
    def __init__(self, intents: dict[str, ExtractedIntent]) -> None:
        from itirf.contracts import IntentMode

        self._intents = intents
        self.capabilities = ProviderCapabilities(
            "domain-fixtures", "1.0.0", frozenset(IntentMode)
        )

    def extract(self, text: str) -> ExtractedIntent:
        try:
            return self._intents[text]
        except KeyError as error:
            raise ValueError("input is not present in domain fixtures") from error


def _json(value: Any) -> str:
    return json.dumps(asdict(value) if hasattr(value, "__dataclass_fields__") else value, sort_keys=True)


def _fixture_framework(directory: Path):
    pack = load_domain_pack(directory)
    intents = {
        fixture.text: ExtractedIntent(
            fixture.text,
            fixture.intent_mode,
            fixture.business_action,
            fixture.business_object,
            confidence=0.95,
        )
        for fixture in pack.fixtures
    }
    if not intents:
        raise ValueError("domain pack has no fixtures")
    framework = (
        IntentFrameworkBuilder()
        .with_provider(_FixtureProvider(intents))
        .add_domain_pack(pack)
        .build()
    )
    return pack, framework


def load_deployment_bundle(deployment_root: str | Path):
    root = Path(deployment_root).resolve(strict=True)
    manifest_path = (root / "frameworks" / "default" / "manifest.json").resolve(
        strict=True
    )
    if not manifest_path.is_relative_to(root):
        raise ValueError("deployment manifest escapes deployment root")
    manifest = load_framework_manifest(manifest_path)
    domains = DomainPackRegistry()
    domains_root = (root / "domains").resolve(strict=True)
    for reference in manifest.domain_packs:
        pack_root = (domains_root / reference.identifier).resolve(strict=True)
        versioned = pack_root / reference.version
        directory = versioned.resolve(strict=True) if versioned.exists() else pack_root
        if not directory.is_relative_to(domains_root):
            raise ValueError("domain pack escapes deployment domains root")
        pack = load_domain_pack(directory)
        if pack.version != reference.version:
            raise ValueError(
                f"domain pack version mismatch: expected {reference.version}, "
                f"found {pack.version}"
            )
        domains.register(pack)
    policies_root = (root / "policies").resolve(strict=True)
    policy_path = (
        policies_root / manifest.policy.identifier / "policy.json"
    ).resolve(strict=True)
    if not policy_path.is_relative_to(policies_root):
        raise ValueError("policy pack escapes deployment policies root")
    policies = PolicyRegistry().register(load_policy_pack(policy_path))
    return compile_runtime_bundle(
        manifest,
        create_default_provider_registry(),
        domains,
        policies,
    )


def _operator_principal(bundle, *roles: str) -> ClientPrincipal:
    subject = os.environ.get("ITIRF_OPERATOR_SUBJECT", "")
    if not subject.strip():
        raise PermissionError("ITIRF_OPERATOR_SUBJECT is required")
    return ClientPrincipal(
        bundle.manifest.client_identifier,
        subject,
        tuple(roles),
        "local-operator",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="itirf")
    parser.add_argument(
        "--deployment-root",
        type=Path,
        default=os.environ.get("ITIRF_DEPLOYMENT_ROOT"),
    )
    parser.add_argument(
        "--data-root",
        type=Path,
        default=os.environ.get("ITIRF_DATA_ROOT"),
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("validate-domain", "validate-policy", "validate-manifest"):
        command = commands.add_parser(name)
        command.add_argument("path", type=Path)
    release_evidence = commands.add_parser("validate-release-evidence")
    release_evidence.add_argument("path", type=Path)
    for name in ("run-fixtures", "evaluate"):
        command = commands.add_parser(name)
        command.add_argument("domain", type=Path)
    benchmark = commands.add_parser("benchmark")
    benchmark.add_argument("text")
    benchmark.add_argument("--iterations", type=int, default=100)
    benchmark.add_argument("--concurrency", type=int, default=1)
    replay = commands.add_parser("replay")
    replay.add_argument("extraction", type=Path)
    replay.add_argument("--domain-scope", action="append")
    diff = commands.add_parser("diff")
    diff.add_argument("left", type=Path)
    diff.add_argument("right", type=Path)
    migrate = commands.add_parser("migrate-client-data")
    migrate.add_argument("kind", choices=("reviews", "feedback", "artifacts"))
    migrate.add_argument("source", type=Path)
    migrate.add_argument("destination", type=Path)
    migrate.add_argument("--client-id", required=True)
    migrate.add_argument("--apply", action="store_true")
    migrate.add_argument("--canary", action="store_true")
    rollback = commands.add_parser("rollback-client-data")
    rollback.add_argument("report", type=Path)
    rollback.add_argument("--client-id", required=True)
    draft_create = commands.add_parser("pack-draft-create")
    draft_create.add_argument("identifier")
    draft_create.add_argument("pack_identifier")
    draft_create.add_argument("sources", type=Path, nargs="+")
    draft_extract = commands.add_parser("pack-draft-extract")
    draft_extract.add_argument("identifier")
    draft_extract.add_argument("bootstrap", type=Path)
    draft_extract.add_argument("--model", default="fastino/gliner2-base-v1")
    draft_proposals = commands.add_parser("pack-draft-import-proposals-json")
    draft_proposals.add_argument("identifier")
    draft_proposals.add_argument("proposals", type=Path)
    draft_definition = commands.add_parser("pack-draft-import-definition")
    draft_definition.add_argument("identifier")
    draft_definition.add_argument("domain", type=Path)
    draft_definition.add_argument("version")
    draft_definition_json = commands.add_parser("pack-draft-import-definition-json")
    draft_definition_json.add_argument("identifier")
    draft_definition_json.add_argument("definition", type=Path)
    draft_approve = commands.add_parser("pack-draft-approve")
    draft_approve.add_argument("identifier")
    draft_validate = commands.add_parser("pack-draft-validate")
    draft_validate.add_argument("identifier")
    draft_validate.add_argument("output", type=Path)
    draft_status = commands.add_parser("pack-draft-status")
    draft_status.add_argument("identifier", nargs="?")
    draft_publish = commands.add_parser("pack-draft-publish")
    draft_publish.add_argument("identifier")
    draft_publish.add_argument("evaluation", type=Path)
    draft_publish.add_argument("checkpoint_digest")
    pack_rollback = commands.add_parser("pack-rollback")
    pack_rollback.add_argument("pack_identifier")
    pack_rollback.add_argument("version")
    return parser


def _migration_manager(args, bundle) -> ClientMigrationManager:
    if args.data_root is None:
        raise ValueError("data root is required for migration operations")
    principal = _operator_principal(bundle, "migration-admin")
    if args.client_id != bundle.manifest.client_identifier:
        raise PermissionError("migration target does not match deployment manifest")
    return ClientMigrationManager(
        args.data_root,
        DeploymentBinding(
            args.client_id,
            args.client_id,
            bundle.manifest.content_digest,
        ),
        bundle.configuration_digest,
        bundle.manifest.contract_version,
        principal,
    )


def _migrate_client_data(args, bundle) -> dict[str, Any]:
    return _migration_manager(args, bundle).migrate(
        args.kind,
        args.source,
        args.destination,
        apply=args.apply,
        canary=args.canary,
    )


def _pack_context(args, *roles: str):
    if args.deployment_root is None or args.data_root is None:
        raise ValueError("deployment root and data root are required")
    bundle = load_deployment_bundle(args.deployment_root)
    principal = _operator_principal(bundle, "ontology-curator", *roles)
    binding = DeploymentBinding(
        bundle.manifest.client_identifier,
        bundle.manifest.client_identifier,
        bundle.manifest.content_digest,
    )
    storage = ClientStorageFactory(args.data_root, binding)
    repository = storage.pack_draft_repository()
    service = OntologyReviewService(
        repository,
        bundle.manifest.client_identifier,
        principal,
        audit_sink=storage.audit_store(),
    )
    return bundle, principal, storage, repository, service


def _pack_command(args) -> dict[str, Any]:
    roles = {
        "pack-draft-approve": ("ontology-approver",),
        "pack-draft-publish": ("ontology-publisher",),
        "pack-rollback": ("ontology-publisher",),
    }.get(args.command, ())
    bundle, principal, storage, repository, service = _pack_context(args, *roles)
    if args.command == "pack-draft-create":
        ingestion = SourceIngestionService(bundle.manifest.client_identifier, principal)
        sources = tuple(
            ingestion.ingest(path.name, path.read_bytes()) for path in args.sources
        )
        aggregate = service.create(args.identifier, args.pack_identifier, sources)
    elif args.command == "pack-draft-extract":
        from itirf.adapters import GLiNER2OntologyCandidateProvider, GLiNER2Provider

        baseline = load_domain_pack(args.bootstrap)
        provider = GLiNER2Provider(
            model_name=args.model,
            **ontology_provider_configuration((baseline,)),
        )
        proposals = GLiNER2OntologyCandidateProvider(provider).propose(
            repository.get(args.identifier).sections
        )
        aggregate = service.record_proposals(args.identifier, proposals)
    elif args.command == "pack-draft-import-proposals-json":
        current = repository.get(args.identifier)
        value = json.loads(args.proposals.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("ontology proposals must be a JSON object")
        aggregate = service.record_proposals(
            args.identifier,
            ontology_proposals_from_mapping(value, current.sections),
        )
    elif args.command == "pack-draft-import-definition":
        definition = definition_from_domain_pack(load_domain_pack(args.domain), args.version)
        aggregate = service.set_definition(args.identifier, definition)
    elif args.command == "pack-draft-import-definition-json":
        value = json.loads(args.definition.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("reviewed pack definition must be a JSON object")
        aggregate = service.set_definition(
            args.identifier, pack_definition_from_mapping(value)
        )
    elif args.command == "pack-draft-approve":
        aggregate = service.approve(args.identifier)
    elif args.command == "pack-draft-validate":
        aggregate, pack = service.validate(args.identifier, args.output)
        return {
            "identifier": aggregate.draft.identifier,
            "status": aggregate.draft.status.value,
            "pack_digest": pack.content_digest,
        }
    elif args.command == "pack-draft-publish":
        evaluation = EvaluationReport(**json.loads(args.evaluation.read_text(encoding="utf-8")))
        aggregate = PrivatePackPublisher(
            args.deployment_root,
            repository,
            bundle.manifest.client_identifier,
            principal,
            audit_sink=storage.audit_store(),
        ).publish(
            args.identifier,
            evaluation,
            checkpoint_digest=args.checkpoint_digest,
        )
    elif args.command == "pack-rollback":
        PrivatePackPublisher(
            args.deployment_root,
            repository,
            bundle.manifest.client_identifier,
            principal,
            audit_sink=storage.audit_store(),
        ).rollback(args.pack_identifier, args.version)
        return {"pack_identifier": args.pack_identifier, "version": args.version, "status": "ROLLED_BACK"}
    else:
        if args.identifier:
            items = (repository.get(args.identifier),)
        else:
            items = repository.list()
        return {
            "drafts": [
                {
                    "identifier": item.draft.identifier,
                    "pack_identifier": item.draft.pack_identifier,
                    "revision": item.draft.revision,
                    "status": item.draft.status.value,
                    "sources": len(item.sources),
                    "candidates": len(item.proposals.candidates) if item.proposals else 0,
                    "approvers": [approval.approver_subject for approval in item.approvals],
                }
                for item in items
            ]
        }
    return {
        "identifier": aggregate.draft.identifier,
        "revision": aggregate.draft.revision,
        "status": aggregate.draft.status.value,
    }


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "validate-domain":
            value = load_domain_pack(args.path)
            output = {"valid": True, "identifier": value.identifier, "version": value.version}
        elif args.command == "validate-policy":
            value = load_policy_pack(args.path)
            output = {"valid": True, "identifier": value.identifier, "version": value.version}
        elif args.command == "validate-manifest":
            value = load_framework_manifest(args.path)
            output = {"valid": True, "identifier": value.identifier, "version": value.version}
        elif args.command == "validate-release-evidence":
            if args.deployment_root is None:
                raise ValueError("deployment root is required")
            bundle = load_deployment_bundle(args.deployment_root)
            evidence = validate_production_release_evidence(
                json.loads(args.path.read_text(encoding="utf-8")),
                bundle.manifest.client_identifier,
            )
            output = {"valid": True, **asdict(evidence)}
        elif args.command in {"run-fixtures", "evaluate"}:
            pack, framework = _fixture_framework(args.domain)
            cases = tuple(
                EvaluationCase(
                    fixture.text,
                    pack.identifier,
                    fixture.expected_journey,
                    ConversionStatus.PASSED,
                )
                for fixture in pack.fixtures
            )
            output = asdict(evaluate_framework(framework, cases))
        elif args.command == "benchmark":
            if args.deployment_root is None:
                raise ValueError("deployment root is required")
            bundle = load_deployment_bundle(args.deployment_root)
            output = asdict(
                benchmark_framework(
                    bundle.build_framework(),
                    (args.text,),
                    principal=_operator_principal(bundle, "resolver"),
                    iterations=args.iterations,
                    concurrency=args.concurrency,
                )
            )
        elif args.command == "replay":
            from itirf.replay import replay_extraction

            if args.deployment_root is None or args.data_root is None:
                raise ValueError("deployment root and data root are required")
            bundle = load_deployment_bundle(args.deployment_root)
            principal = _operator_principal(bundle, "resolver", "replayer")
            extracted = deserialize_artifact(
                args.extraction.read_text(encoding="utf-8"),
                "extracted_intent",
                ExtractedIntent,
                bundle.manifest.client_identifier,
                bundle.configuration_digest,
                bundle.manifest.contract_version,
            )
            output = asdict(
                replay_extraction(
                    bundle,
                    extracted,
                    principal,
                    tuple(args.domain_scope) if args.domain_scope else None,
                )
            )
            binding = DeploymentBinding(
                bundle.manifest.client_identifier,
                bundle.manifest.client_identifier,
                bundle.manifest.content_digest,
            )
            ClientStorageFactory(args.data_root, binding).sqlite_store(
                bundle.manifest.contract_version
            ).emit(
                AuditEvent(
                    bundle.manifest.client_identifier,
                    principal.subject,
                    "replay.completed",
                    args.extraction.name,
                    datetime.now(timezone.utc).isoformat(),
                    "succeeded",
                    bundle.configuration_digest,
                )
            )
        elif args.command == "migrate-client-data":
            if args.deployment_root is None:
                raise ValueError("deployment root is required")
            output = _migrate_client_data(
                args, load_deployment_bundle(args.deployment_root)
            )
        elif args.command == "rollback-client-data":
            if args.deployment_root is None:
                raise ValueError("deployment root is required")
            bundle = load_deployment_bundle(args.deployment_root)
            output = _migration_manager(args, bundle).rollback(args.report)
        elif args.command.startswith("pack-"):
            output = _pack_command(args)
        else:
            left = json.loads(args.left.read_text(encoding="utf-8"))
            right = json.loads(args.right.read_text(encoding="utf-8"))
            output = {"differences": semantic_diff(left, right)}
        print(_json(output))
        return 0
    except Exception as error:
        print(
            json.dumps(
                {"error": type(error).__name__, "message": str(error)}, sort_keys=True
            ),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())