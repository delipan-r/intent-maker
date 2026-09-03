from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Mapping


TESTS = {
    "openai": "tests.test_provider_live_integration.LiveProviderIntegrationTests.test_openai_actual_api",
    "ollama": "tests.test_provider_live_integration.LiveProviderIntegrationTests.test_ollama_actual_server_and_model",
    "gliner2": "tests.test_provider_live_integration.LiveProviderIntegrationTests.test_gliner2_installed_runtime_and_model_api",
    "grammar-rewriter": "tests.test_grammar_rewriter_live_integration.LiveGrammarRewriterIntegrationTests.test_real_model_loads_from_local_cache_and_generates",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run one live integration and write credential-free evidence"
    )
    parser.add_argument("target", choices=tuple(TESTS))
    parser.add_argument("--model", required=True)
    parser.add_argument("--revision", default="")
    parser.add_argument("--endpoint", default="")
    parser.add_argument("--allow-model-download", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("live-certification.json"))
    return parser


def _require_prerequisites(target: str, environment: Mapping[str, str]) -> None:
    if target == "openai" and not environment.get("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is required to certify OpenAI")
    if target == "ollama" and not environment.get("ITIRF_OLLAMA_BASE_URL"):
        raise RuntimeError("ITIRF_OLLAMA_BASE_URL is required to certify Ollama")
    modules = {
        "gliner2": ("gliner2",),
        "grammar-rewriter": ("transformers", "torch"),
    }.get(target, ())
    missing = [name for name in modules if importlib.util.find_spec(name) is None]
    if missing:
        raise RuntimeError(f"missing certification dependencies: {', '.join(missing)}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    environment = os.environ.copy()
    environment["ITIRF_RUN_LIVE_TESTS"] = "1"
    environment["ITIRF_LIVE_PROVIDERS"] = args.target
    if args.target == "openai":
        environment["ITIRF_OPENAI_MODEL"] = args.model
        if args.endpoint:
            environment["ITIRF_OPENAI_BASE_URL"] = args.endpoint
    elif args.target == "ollama":
        environment["ITIRF_OLLAMA_MODEL"] = args.model
        environment["ITIRF_OLLAMA_BASE_URL"] = args.endpoint
    elif args.target == "gliner2":
        environment["ITIRF_GLINER2_MODEL"] = args.model
    else:
        environment["ITIRF_RUN_GRAMMAR_MODEL_TEST"] = "1"
        environment["ITIRF_GRAMMAR_MODEL"] = args.model
        environment["ITIRF_GRAMMAR_MODEL_REVISION"] = args.revision
        if args.allow_model_download:
            environment["ITIRF_ALLOW_MODEL_DOWNLOAD"] = "1"

    try:
        _require_prerequisites(args.target, environment)
        completed = subprocess.run(
            [sys.executable, "-m", "unittest", TESTS[args.target], "-v"],
            env=environment,
            capture_output=True,
            text=True,
        )
        if completed.stdout:
            print(completed.stdout, end="")
        if completed.stderr:
            print(completed.stderr, end="", file=sys.stderr)
        result = "passed" if completed.returncode == 0 else "failed"
        return_code = completed.returncode
    except Exception as error:
        print(str(error), file=sys.stderr)
        result = "failed"
        return_code = 2

    evidence = {
        "schema_version": "1.0",
        "target": args.target,
        "model": args.model,
        "revision": args.revision or None,
        "endpoint": args.endpoint or None,
        "commit": os.getenv("GITHUB_SHA"),
        "tested_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "result": result,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return return_code


if __name__ == "__main__":
    raise SystemExit(main())