import json
import shutil
import tempfile
import unittest
from pathlib import Path

from itirf.configuration import PackCompileError, load_domain_pack, load_policy_pack


ROOT = Path(__file__).resolve().parents[1]


class ConfigurationCompilerTests(unittest.TestCase):
    def copy_insurance_pack(self, destination: Path) -> Path:
        pack = destination / "insurance"
        shutil.copytree(ROOT / "domains" / "insurance", pack)
        return pack

    def test_loads_external_insurance_pack_with_stable_digest(self) -> None:
        first = load_domain_pack(ROOT / "domains" / "insurance")
        second = load_domain_pack(ROOT / "domains" / "insurance")

        self.assertEqual(first.identifier, "insurance")
        self.assertEqual(first.journeys[0].identifier, "claim_submission")
        self.assertIn("insured loss", first.description)
        self.assertEqual(first.action_aliases["lodge"][0], "submit")
        self.assertEqual(
            first.object_aliases["request for reimbursement"][0], "claim"
        )
        self.assertIn("Lodge a request", first.journeys[0].examples[1])
        self.assertEqual(first.content_digest, second.content_digest)
        self.assertEqual(len(first.content_digest), 64)

    def test_loads_external_policy_with_stable_digest(self) -> None:
        first = load_policy_pack(ROOT / "policies" / "default" / "policy.json")
        second = load_policy_pack(ROOT / "policies" / "default" / "policy.json")

        self.assertEqual(first.identifier, "default")
        self.assertEqual(first.content_digest, second.content_digest)
        self.assertEqual(len(first.content_digest), 64)

    def test_missing_template_reference_fails_before_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            (directory / "manifest.json").write_text(
                json.dumps({"identifier": "invalid", "version": "1.0.0"}),
                encoding="utf-8",
            )
            (directory / "vocabulary.json").write_text(
                json.dumps({"invalid": 1}), encoding="utf-8"
            )
            (directory / "business_journeys.json").write_text(
                json.dumps(
                    [
                        {
                            "identifier": "invalid_journey",
                            "action": "do",
                            "business_object": "thing",
                            "template": "missing",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            (directory / "step_templates.json").write_text(
                json.dumps({"other": [{"intent": "noop"}]}), encoding="utf-8"
            )

            with self.assertRaisesRegex(PackCompileError, "missing template"):
                load_domain_pack(directory)

    def test_unknown_policy_field_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "policy.json"
            path.write_text(json.dumps({"unknown": True}), encoding="utf-8")

            with self.assertRaisesRegex(PackCompileError, "unknown policy fields"):
                load_policy_pack(path)

    def test_unsupported_contract_version_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            pack = self.copy_insurance_pack(Path(temporary_directory))
            manifest_path = pack / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["contract_version"] = "9.0.0"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            with self.assertRaisesRegex(PackCompileError, "unsupported contract version"):
                load_domain_pack(pack)

    def test_duplicate_json_keys_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            pack = self.copy_insurance_pack(Path(temporary_directory))
            (pack / "vocabulary.json").write_text(
                '{"claim": 10, "claim": 8}', encoding="utf-8"
            )

            with self.assertRaisesRegex(PackCompileError, "duplicate JSON key"):
                load_domain_pack(pack)

    def test_circular_template_references_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            pack = self.copy_insurance_pack(Path(temporary_directory))
            templates_path = pack / "step_templates.json"
            templates = json.loads(templates_path.read_text(encoding="utf-8"))
            templates["claim_submission"] = [{"include": "shared"}]
            templates["shared"] = [{"include": "claim_submission"}]
            templates_path.write_text(json.dumps(templates), encoding="utf-8")

            with self.assertRaisesRegex(PackCompileError, "circular template reference"):
                load_domain_pack(pack)

    def test_ambiguous_journey_priorities_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            pack = self.copy_insurance_pack(Path(temporary_directory))
            journeys_path = pack / "business_journeys.json"
            journeys = json.loads(journeys_path.read_text(encoding="utf-8"))
            duplicate = dict(journeys[0])
            duplicate["identifier"] = "second_submission"
            journeys.append(duplicate)
            journeys_path.write_text(json.dumps(journeys), encoding="utf-8")

            with self.assertRaisesRegex(PackCompileError, "ambiguous journey priority"):
                load_domain_pack(pack)

    def test_unknown_entity_reference_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            pack = self.copy_insurance_pack(Path(temporary_directory))
            journeys_path = pack / "business_journeys.json"
            journeys = json.loads(journeys_path.read_text(encoding="utf-8"))
            journeys[0]["required_entities"] = ["missing_entity"]
            journeys_path.write_text(json.dumps(journeys), encoding="utf-8")

            with self.assertRaisesRegex(PackCompileError, "unknown entities"):
                load_domain_pack(pack)

    def test_fixture_expectation_must_reference_a_journey(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            pack = self.copy_insurance_pack(Path(temporary_directory))
            fixtures_path = pack / "fixtures.json"
            fixtures = json.loads(fixtures_path.read_text(encoding="utf-8"))
            fixtures[0]["expected_journey"] = "missing"
            fixtures_path.write_text(json.dumps(fixtures), encoding="utf-8")

            with self.assertRaisesRegex(PackCompileError, "unknown journey"):
                load_domain_pack(pack)

    def test_fixture_signature_must_match_journey(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            pack = self.copy_insurance_pack(Path(temporary_directory))
            fixtures_path = pack / "fixtures.json"
            fixtures = json.loads(fixtures_path.read_text(encoding="utf-8"))
            fixtures[0]["business_action"] = "cancel"
            fixtures_path.write_text(json.dumps(fixtures), encoding="utf-8")

            with self.assertRaisesRegex(PackCompileError, "action/object signature"):
                load_domain_pack(pack)

    def test_invalid_external_ambiguity_mapping_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "policy.json"
            path.write_text(
                json.dumps({"ambiguity_severities": {"RULE": "MAYBE"}}),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(PackCompileError, "HARD or SOFT"):
                load_policy_pack(path)

    def test_non_positive_vocabulary_weight_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            pack = self.copy_insurance_pack(Path(temporary_directory))
            vocabulary_path = pack / "vocabulary.json"
            vocabulary = json.loads(vocabulary_path.read_text(encoding="utf-8"))
            vocabulary["claim"] = 0
            vocabulary_path.write_text(json.dumps(vocabulary), encoding="utf-8")

            with self.assertRaisesRegex(PackCompileError, "positive integer"):
                load_domain_pack(pack)

    def test_case_insensitive_alias_conflict_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            pack = self.copy_insurance_pack(Path(temporary_directory))
            manifest_path = pack / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["action_aliases"]["FILING"] = {
                "action": "submit",
                "confidence": 0.8,
            }
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            with self.assertRaisesRegex(PackCompileError, "conflicting alias"):
                load_domain_pack(pack)

    def test_unsearchable_journey_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            pack = self.copy_insurance_pack(Path(temporary_directory))
            journeys_path = pack / "business_journeys.json"
            journeys = json.loads(journeys_path.read_text(encoding="utf-8"))
            journeys[0]["business_object"] = "invoice"
            journeys_path.write_text(json.dumps(journeys), encoding="utf-8")

            with self.assertRaisesRegex(PackCompileError, "unreachable journey"):
                load_domain_pack(pack)


if __name__ == "__main__":
    unittest.main()