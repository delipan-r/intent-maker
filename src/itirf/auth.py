from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from itirf.contracts import ClientPrincipal, DeploymentBinding


@dataclass(frozen=True)
class OidcConfiguration:
    issuer: str
    audience: str
    jwks_url: str
    algorithms: tuple[str, ...] = ("RS256",)
    organization_claim: str = "org_id"
    roles_claim: str = "roles"

    def __post_init__(self) -> None:
        if not all(
            value.strip()
            for value in (
                self.issuer,
                self.audience,
                self.jwks_url,
                self.organization_claim,
                self.roles_claim,
            )
        ):
            raise ValueError("OIDC configuration fields are required")
        if not self.algorithms or any(not item.strip() for item in self.algorithms):
            raise ValueError("at least one OIDC algorithm is required")
        if any(item.casefold() == "none" for item in self.algorithms):
            raise ValueError("unsigned JWT algorithms are not allowed")


class OidcAuthenticator:
    def __init__(
        self,
        configuration: OidcConfiguration,
        binding: DeploymentBinding,
        key_resolver: Callable[[str], Any] | None = None,
    ) -> None:
        self._configuration = configuration
        self._binding = binding
        self._key_resolver = key_resolver

    def authenticate(self, token: str) -> ClientPrincipal:
        if not token.strip():
            raise PermissionError("bearer token is required")
        try:
            import jwt

            key = (
                self._key_resolver(token)
                if self._key_resolver is not None
                else jwt.PyJWKClient(
                    self._configuration.jwks_url,
                    cache_keys=True,
                    lifespan=300,
                ).get_signing_key_from_jwt(token).key
            )
            claims: Mapping[str, Any] = jwt.decode(
                token,
                key,
                algorithms=list(self._configuration.algorithms),
                audience=self._configuration.audience,
                issuer=self._configuration.issuer,
                options={
                    "require": [
                        "exp",
                        "iat",
                        "sub",
                        self._configuration.organization_claim,
                        self._configuration.roles_claim,
                    ]
                },
            )
        except Exception as error:
            raise PermissionError("token validation failed") from error

        organization = claims.get(self._configuration.organization_claim)
        subject = claims.get("sub")
        role_value = claims.get(self._configuration.roles_claim)
        if not isinstance(organization, str) or not isinstance(subject, str):
            raise PermissionError("token identity claims are invalid")
        if isinstance(role_value, str):
            roles = (role_value,)
        elif isinstance(role_value, (list, tuple)) and role_value and all(
            isinstance(item, str) for item in role_value
        ):
            roles = tuple(role_value)
        else:
            raise PermissionError("token roles claim is invalid")
        try:
            principal = ClientPrincipal(
                organization,
                subject,
                roles,
                self._configuration.issuer,
            )
            self._binding.authorize(principal)
            return principal
        except (ValueError, PermissionError) as error:
            raise PermissionError("token is not authorized for this deployment") from error