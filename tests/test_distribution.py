import unittest
import tempfile
from pathlib import Path
import zipfile

from tools.check_distribution import forbidden_entry, inspect_wheel


class DistributionPolicyTests(unittest.TestCase):
    def test_private_deployment_paths_are_forbidden(self) -> None:
        for path in (
            "itirf/domains/client-a/pack.json",
            "itirf/frameworks/default/manifest.json",
            ".itirf/client-a/reviews.json",
            "itirf/fixtures/private.json",
            "itirf/policies/client-a/policy.json",
            "client-a/audit.jsonl",
            "client-a/client.sqlite3",
        ):
            with self.subTest(path=path):
                self.assertTrue(forbidden_entry(path))

    def test_framework_code_is_allowed(self) -> None:
        self.assertFalse(forbidden_entry("itirf/review/service.py"))
        self.assertFalse(forbidden_entry("itirf/serialization.py"))

    def test_secret_material_in_wheel_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            wheel = Path(temporary_directory) / "test.whl"
            with zipfile.ZipFile(wheel, "w") as archive:
                archive.writestr(
                    "itirf/config.txt",
                    "-----BEGIN PRIVATE KEY-----\nsecret",
                )
            with self.assertRaisesRegex(ValueError, "secret material"):
                inspect_wheel(wheel)


if __name__ == "__main__":
    unittest.main()