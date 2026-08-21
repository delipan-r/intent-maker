import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from itirf import serialize_artifact
from itirf.cli import load_deployment_bundle, main


ROOT = Path(__file__).resolve().parents[1]


class CliTests(unittest.TestCase):
    def test_pack_builder_commands_are_exposed(self) -> None:
        from itirf.cli import build_parser

        for command in (
            "pack-draft-create",
            "pack-draft-extract",
            "pack-draft-import-proposals-json",
            "pack-draft-import-definition",
            "pack-draft-import-definition-json",
            "pack-draft-approve",
            "pack-draft-validate",
            "pack-draft-status",
            "pack-draft-publish",
            "pack-rollback",
        ):
            with self.subTest(command=command):
                with self.assertRaises(SystemExit) as raised:
                    build_parser().parse_args([command, "--help"])
                self.assertEqual(raised.exception.code, 0)

    def invoke(self, arguments):
        output = io.StringIO()
        errors = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = main(arguments)
        return code, output.getvalue(), errors.getvalue()

    def test_validate_domain_returns_machine_readable_json(self) -> None:
        code, output, _ = self.invoke(
            ["validate-domain", str(ROOT / "domains" / "insurance")]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output)["identifier"], "insurance")

    def test_evaluate_domain_fixtures(self) -> None:
        code, output, _ = self.invoke(
            ["evaluate", str(ROOT / "domains" / "insurance")]
        )
        self.assertEqual(code, 0)
        self.assertGreater(json.loads(output)["case_count"], 0)

    def test_invalid_configuration_returns_stable_error_exit(self) -> None:
        code, _, errors = self.invoke(["validate-policy", "missing.json"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(errors)["error"], "PackCompileError")

    def test_deployment_loader_compiles_only_manifest_components(self) -> None:
        bundle = load_deployment_bundle(ROOT)
        selected = tuple(reference.identifier for reference in bundle.manifest.domain_packs)
        self.assertEqual(
            tuple(pack.identifier for pack in bundle.domain_packs), selected
        )

    def test_runtime_command_requires_deployment_root(self) -> None:
        code, _, errors = self.invoke(["benchmark", "Submit a claim"])
        self.assertEqual(code, 2)
        self.assertIn("deployment root", json.loads(errors)["message"])

    def test_replay_writes_deployment_owned_audit_event(self) -> None:
        bundle = load_deployment_bundle(ROOT)
        extracted = bundle.provider.extract(
            "Verify insurance claim submission is successful"
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            extraction = Path(temporary_directory) / "extraction.json"
            extraction.write_text(
                serialize_artifact(
                    extracted,
                    "extracted_intent",
                    bundle.manifest.client_identifier,
                    contract_version=bundle.manifest.contract_version,
                    configuration_digest=bundle.configuration_digest,
                ),
                encoding="utf-8",
            )
            previous = os.environ.get("ITIRF_OPERATOR_SUBJECT")
            os.environ["ITIRF_OPERATOR_SUBJECT"] = "replay-operator"
            try:
                code, _, errors = self.invoke(
                    [
                        "--deployment-root",
                        str(ROOT),
                        "--data-root",
                        temporary_directory,
                        "replay",
                        str(extraction),
                        "--domain-scope",
                        "insurance",
                    ]
                )
            finally:
                if previous is None:
                    os.environ.pop("ITIRF_OPERATOR_SUBJECT", None)
                else:
                    os.environ["ITIRF_OPERATOR_SUBJECT"] = previous
            self.assertEqual(code, 0, errors)
            from itirf import SqliteClientStore

            audit = SqliteClientStore(
                Path(temporary_directory) / "local-demo" / "client.sqlite3",
                "local-demo",
            ).events()
            self.assertEqual(audit[-1].action, "replay.completed")

    def test_client_data_migration_is_dry_run_first_and_audited(self) -> None:
        legacy_case = {
            "identifier": "case-legacy",
            "result": {
                "source_text": "legacy",
                "conversion_status": "NEEDS_HUMAN_REVIEW",
                "ready_for_rag_retrieval": False,
                "human_review_required": True,
                "domain": None,
                "journey": None,
            },
            "status": "PENDING",
            "created_at": "now",
            "updated_at": "now",
            "revision": 1,
            "history": [
                {
                    "sequence": 1,
                    "status": "PENDING",
                    "actor_id": "legacy",
                    "occurred_at": "now",
                }
            ],
        }
        envelope = {
            "artifact_type": "review_case",
            "artifact_version": "1.7.0",
            "contract_version": "1.6.0",
            "configuration_digest": "",
            "payload": legacy_case,
            "integrity_digest": "legacy",
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            source = Path(temporary_directory) / "legacy.json"
            data_root = Path(temporary_directory) / "data"
            destination = data_root / "local-demo" / "reviews.json"
            source.write_text(json.dumps([json.dumps(envelope)]), encoding="utf-8")
            previous = os.environ.get("ITIRF_OPERATOR_SUBJECT")
            os.environ["ITIRF_OPERATOR_SUBJECT"] = "migration-admin"
            try:
                base = [
                    "--deployment-root",
                    str(ROOT),
                    "--data-root",
                    str(data_root),
                    "migrate-client-data",
                    "reviews",
                    str(source),
                    str(destination),
                    "--client-id",
                    "local-demo",
                ]
                code, output, _ = self.invoke(base)
                self.assertEqual(code, 0)
                self.assertFalse(json.loads(output)["applied"])
                self.assertFalse(destination.exists())
                code, output, _ = self.invoke(base + ["--apply"])
                self.assertEqual(code, 0)
                report = json.loads(output)
                self.assertTrue(report["applied"])
                self.assertTrue(destination.exists())
                report_path = (
                    data_root
                    / "local-demo"
                    / "migrations"
                    / f"{report['report_digest']}.json"
                )
                self.assertTrue(
                    report_path.exists()
                )
                self.assertTrue(
                    (
                        Path(temporary_directory)
                        / "data"
                        / "local-demo"
                        / "client.sqlite3"
                    ).exists()
                )
                code, output, errors = self.invoke(
                    [
                        "--deployment-root",
                        str(ROOT),
                        "--data-root",
                        str(data_root),
                        "rollback-client-data",
                        str(report_path),
                        "--client-id",
                        "local-demo",
                    ]
                )
                self.assertEqual(code, 0, errors)
                self.assertTrue(json.loads(output)["rolled_back"])
                self.assertFalse(destination.exists())
            finally:
                if previous is None:
                    os.environ.pop("ITIRF_OPERATOR_SUBJECT", None)
                else:
                    os.environ["ITIRF_OPERATOR_SUBJECT"] = previous

    def test_migration_quarantines_foreign_records_and_canaries_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_root = Path(temporary_directory) / "data"
            client_root = data_root / "local-demo"
            foreign = Path(temporary_directory) / "foreign.json"
            foreign.write_text(
                json.dumps(
                    [
                        {
                            "identifier": "foreign-feedback",
                            "client_identifier": "client-b",
                            "target_type": "domain",
                            "target_identifier": "insurance",
                            "value": 0.1,
                            "source_decision": "case-1",
                            "provenance": "legacy",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            bundle = load_deployment_bundle(ROOT)
            artifact_source = Path(temporary_directory) / "artifacts.json"
            artifact_source.write_text(
                json.dumps(
                    [
                        serialize_artifact(
                            {"value": "legacy"},
                            "generic",
                            "local-demo",
                            configuration_digest=bundle.configuration_digest,
                        )
                    ]
                ),
                encoding="utf-8",
            )
            previous = os.environ.get("ITIRF_OPERATOR_SUBJECT")
            os.environ["ITIRF_OPERATOR_SUBJECT"] = "migration-admin"
            try:
                common = [
                    "--deployment-root",
                    str(ROOT),
                    "--data-root",
                    str(data_root),
                ]
                code, output, errors = self.invoke(
                    common
                    + [
                        "migrate-client-data",
                        "feedback",
                        str(foreign),
                        str(client_root / "feedback.json"),
                        "--client-id",
                        "local-demo",
                        "--apply",
                    ]
                )
                self.assertEqual(code, 0, errors)
                report = json.loads(output)
                self.assertTrue(report["blocked"])
                self.assertEqual(report["quarantine_count"], 1)
                self.assertFalse((client_root / "feedback.json").exists())
                self.assertTrue((client_root / report["quarantine"]).exists())

                code, output, errors = self.invoke(
                    common
                    + [
                        "migrate-client-data",
                        "artifacts",
                        str(artifact_source),
                        str(client_root / "artifacts.json"),
                        "--client-id",
                        "local-demo",
                        "--apply",
                        "--canary",
                    ]
                )
                self.assertEqual(code, 0, errors)
                report = json.loads(output)
                self.assertTrue(report["canary"])
                self.assertTrue((client_root / report["destination"]).exists())
                self.assertFalse((client_root / "artifacts.json").exists())
            finally:
                if previous is None:
                    os.environ.pop("ITIRF_OPERATOR_SUBJECT", None)
                else:
                    os.environ["ITIRF_OPERATOR_SUBJECT"] = previous


if __name__ == "__main__":
    unittest.main()