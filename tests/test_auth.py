import time
import unittest

import jwt

from itirf import DeploymentBinding, OidcAuthenticator, OidcConfiguration


class OidcAuthenticationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.secret = "test-signing-secret-with-sufficient-length"
        self.configuration = OidcConfiguration(
            "https://issuer.example",
            "itirf",
            "https://issuer.example/.well-known/jwks.json",
            algorithms=("HS256",),
        )
        self.authenticator = OidcAuthenticator(
            self.configuration,
            DeploymentBinding("client-a", "client-a", "a" * 64),
            key_resolver=lambda token: self.secret,
        )

    def token(self, **overrides):
        now = int(time.time())
        claims = {
            "iss": "https://issuer.example",
            "aud": "itirf",
            "iat": now,
            "exp": now + 300,
            "sub": "reviewer-1",
            "org_id": "client-a",
            "roles": ["reviewer", "exporter"],
        }
        claims.update(overrides)
        return jwt.encode(claims, self.secret, algorithm="HS256")

    def test_valid_token_creates_deployment_bound_principal(self) -> None:
        principal = self.authenticator.authenticate(self.token())
        self.assertEqual(principal.client_identifier, "client-a")
        principal.require_role("reviewer")

    def test_wrong_client_and_audience_fail_closed(self) -> None:
        for token in (
            self.token(org_id="client-b"),
            self.token(aud="other-service"),
        ):
            with self.subTest(token=token[-8:]):
                with self.assertRaises(PermissionError):
                    self.authenticator.authenticate(token)

    def test_expired_or_unsigned_tokens_fail_closed(self) -> None:
        with self.assertRaises(PermissionError):
            self.authenticator.authenticate(self.token(exp=int(time.time()) - 1))
        with self.assertRaises(ValueError):
            OidcConfiguration(
                "issuer", "audience", "https://issuer/jwks", algorithms=("none",)
            )

    def test_missing_identity_roles_bad_issuer_and_signature_fail_closed(self) -> None:
        for claims in (
            {"org_id": None},
            {"roles": None},
            {"roles": []},
            {"iss": "https://attacker.example"},
        ):
            with self.subTest(claims=claims):
                with self.assertRaises(PermissionError):
                    self.authenticator.authenticate(self.token(**claims))
        invalid_signature = jwt.encode(
            {
                "iss": "https://issuer.example",
                "aud": "itirf",
                "iat": int(time.time()),
                "exp": int(time.time()) + 300,
                "sub": "reviewer",
                "org_id": "client-a",
                "roles": ["reviewer"],
            },
            "different-signing-secret-with-length",
            algorithm="HS256",
        )
        with self.assertRaises(PermissionError):
            self.authenticator.authenticate(invalid_signature)


if __name__ == "__main__":
    unittest.main()