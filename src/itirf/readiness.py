from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Callable
from urllib.request import urlopen

from itirf.auth import OidcConfiguration
from itirf.composition import RuntimeBundle
from itirf.contracts import DeploymentBinding
from itirf.storage import ClientStorageFactory


@dataclass(frozen=True)
class ReadinessReport:
    client_identifier: str
    configuration_digest: str
    checks: tuple[str, ...]


def _probe_jwks(url: str) -> None:
    with urlopen(url, timeout=5) as response:
        document = json.load(response)
    if not isinstance(document, dict) or not isinstance(document.get("keys"), list):
        raise ValueError("OIDC JWKS document must contain a keys array")
    if not document["keys"]:
        raise ValueError("OIDC JWKS document contains no signing keys")


def check_runtime_readiness(
    bundle: RuntimeBundle,
    data_root: str | Path,
    *,
    development: bool = False,
    oidc_configuration: OidcConfiguration | None = None,
    jwks_probe: Callable[[str], None] = _probe_jwks,
) -> ReadinessReport:
    client_identifier = bundle.manifest.client_identifier
    binding = DeploymentBinding(
        client_identifier,
        client_identifier,
        bundle.manifest.content_digest,
    )
    storage = ClientStorageFactory(data_root, binding)
    storage.sqlite_store(bundle.manifest.contract_version)
    storage.artifact_store(
        bundle.configuration_digest,
        bundle.manifest.contract_version,
    )
    checks = ["manifest", "client-storage", "artifact-storage"]
    if development:
        checks.append("development-auth")
    else:
        if oidc_configuration is None:
            raise ValueError("OIDC configuration is required for production readiness")
        jwks_probe(oidc_configuration.jwks_url)
        checks.extend(("oidc-configuration", "oidc-jwks"))
    return ReadinessReport(
        client_identifier,
        bundle.configuration_digest,
        tuple(checks),
    )