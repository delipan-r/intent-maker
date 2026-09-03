import tomllib
import unittest
from pathlib import Path

import itirf
from itirf import load_domain_pack


ROOT = Path(__file__).resolve().parents[1]


class ReleaseConformanceTests(unittest.TestCase):
    def test_package_and_runtime_versions_match_preview_release(self) -> None:
        configuration = tomllib.loads(
            (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        )
        self.assertEqual(configuration["project"]["version"], "0.9.0")
        self.assertEqual(itirf.__version__, configuration["project"]["version"])

    def test_phase_f_governance_documents_are_present(self) -> None:
        required = (
            ROOT / "CHANGELOG.md",
            ROOT / "SECURITY.md",
            ROOT / "docs" / "MIGRATIONS.md",
            ROOT / "docs" / "RELEASE.md",
            ROOT / "docs" / "TRACEABILITY.md",
        )
        for path in required:
            with self.subTest(path=path.name):
                self.assertTrue(path.is_file())
                self.assertGreater(len(path.read_text(encoding="utf-8")), 200)

    def test_traceability_covers_release_requirements(self) -> None:
        traceability = (ROOT / "docs" / "TRACEABILITY.md").read_text(
            encoding="utf-8"
        )
        for requirement in (
            "DET-01",
            "CFG-01",
            "PRV-01",
            "DOM-01",
            "REV-01",
            "FDB-01",
            "ART-01",
            "RPL-01",
            "OPS-01",
            "REL-01",
        ):
            with self.subTest(requirement=requirement):
                self.assertIn(requirement, traceability)

    def test_ci_covers_supported_python_versions_and_package_smoke(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(
            encoding="utf-8"
        )
        for version in ('"3.12"', '"3.13"', '"3.14"'):
            with self.subTest(version=version):
                self.assertIn(version, workflow)
        self.assertIn("package-smoke", workflow)
        self.assertIn("pyproject-build", workflow)
        self.assertIn("streamlit.testing.v1", workflow)

    def test_optional_certification_and_windows_security_are_wired(self) -> None:
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(
            encoding="utf-8"
        )
        certification = (
            ROOT / ".github" / "workflows" / "local-model-certification.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("windows-latest", ci)
        self.assertIn("tests.test_isolation_e2e", ci)
        self.assertIn("tools/run_live_certification.py", certification)
        self.assertIn("actions/upload-artifact@v4", certification)

    def test_distribution_configuration_contains_no_domain_data(self) -> None:
        configuration = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertNotIn("data/insurance", configuration)
        self.assertFalse((ROOT / "src" / "itirf" / "insurance.py").exists())


if __name__ == "__main__":
    unittest.main()