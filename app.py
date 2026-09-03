from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from itirf import (
    IntentFrameworkBuilder,
    artifact_payload_digest,
    create_automation_brief,
    load_domain_pack,
    load_policy_pack,
)
from itirf.adapters import create_default_provider_registry


def main() -> None:
    parser = argparse.ArgumentParser(description="Resolve an insurance test intent")
    parser.add_argument("test_case", help="Natural-language test case")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    framework = (
        IntentFrameworkBuilder()
        .with_provider_registry(create_default_provider_registry())
        .with_provider_name("mock-insurance")
        .add_domain_pack(load_domain_pack(root / "domains" / "insurance"))
        .with_policy(load_policy_pack(root / "policies" / "default" / "policy.json"))
        .build()
    )
    result = framework.resolve(args.test_case)
    source_digest = artifact_payload_digest(result)
    brief = (
        create_automation_brief(result, f"cli-{source_digest[:12]}")
        if result.eligible_for_automation
        else None
    )
    print(
        json.dumps(
            {
                "structured_intent": asdict(result),
                "automation_brief": asdict(brief) if brief is not None else None,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
