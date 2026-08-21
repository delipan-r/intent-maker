import tempfile
import unittest
from dataclasses import replace

from itirf import load_domain_pack
from itirf.pack_builder import compile_pack_definition, definition_from_domain_pack
from tests.support import ROOT


class PackCompilerTests(unittest.TestCase):
    def test_definition_rejects_noncanonical_or_unsafe_versions(self) -> None:
        baseline = definition_from_domain_pack(
            load_domain_pack(ROOT / "domains" / "insurance"), "1.2.0"
        )
        for version in ("1.2", "01.2.0", "1.2.0-beta", "../1.2.0"):
            with self.subTest(version=version):
                with self.assertRaisesRegex(ValueError, "MAJOR.MINOR.PATCH"):
                    replace(baseline, version=version)

    def test_compilation_is_deterministic_and_round_trips_validation(self) -> None:
        baseline = load_domain_pack(ROOT / "domains" / "insurance")
        definition = definition_from_domain_pack(baseline, "1.2.0")
        with tempfile.TemporaryDirectory() as first_directory, tempfile.TemporaryDirectory() as second_directory:
            first = compile_pack_definition(definition, first_directory)
            second = compile_pack_definition(definition, second_directory)
            self.assertEqual(first.content_digest, second.content_digest)
            self.assertEqual(first.journeys, second.journeys)
            self.assertEqual(first.action_aliases, baseline.action_aliases)
            self.assertEqual(first.object_aliases, baseline.object_aliases)


if __name__ == "__main__":
    unittest.main()