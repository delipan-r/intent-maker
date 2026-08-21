import tempfile
import unittest

from itirf import OidcConfiguration, check_runtime_readiness
from itirf.cli import load_deployment_bundle
from tests.test_cli import ROOT


class ReadinessTests(unittest.TestCase):
    def test_development_readiness_creates_bound_stores(self) -> None:
        bundle = load_deployment_bundle(ROOT)
        with tempfile.TemporaryDirectory() as temporary_directory:
            report = check_runtime_readiness(
                bundle,
                temporary_directory,
                development=True,
            )
            self.assertEqual(report.client_identifier, "local-demo")
            self.assertIn("artifact-storage", report.checks)

    def test_production_readiness_requires_oidc_and_usable_jwks(self) -> None:
        bundle = load_deployment_bundle(ROOT)
        with tempfile.TemporaryDirectory() as temporary_directory:
            with self.assertRaisesRegex(ValueError, "OIDC"):
                check_runtime_readiness(bundle, temporary_directory)
            configuration = OidcConfiguration(
                "https://issuer.example",
                "itirf",
                "https://issuer.example/jwks",
            )
            probed = []
            report = check_runtime_readiness(
                bundle,
                temporary_directory,
                oidc_configuration=configuration,
                jwks_probe=probed.append,
            )
            self.assertEqual(probed, [configuration.jwks_url])
            self.assertIn("oidc-jwks", report.checks)


if __name__ == "__main__":
    unittest.main()