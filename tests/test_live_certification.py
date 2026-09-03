import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools import run_live_certification


class LiveCertificationRunnerTests(unittest.TestCase):
    def test_openai_without_credentials_fails_and_writes_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output = Path(temporary_directory) / "evidence.json"
            with mock.patch.dict(os.environ, {}, clear=True):
                return_code = run_live_certification.main(
                    ["openai", "--model", "configured-model", "--output", str(output)]
                )

            self.assertEqual(return_code, 2)
            evidence = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(evidence["target"], "openai")
            self.assertEqual(evidence["result"], "failed")
            self.assertNotIn("credential", evidence)

    def test_ollama_success_writes_credential_free_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output = Path(temporary_directory) / "evidence.json"
            completed = subprocess.CompletedProcess([], 0, "provider passed\n", "")
            with mock.patch.dict(os.environ, {}, clear=True):
                with mock.patch.object(
                    run_live_certification.subprocess,
                    "run",
                    return_value=completed,
                ) as run:
                    return_code = run_live_certification.main(
                        [
                            "ollama",
                            "--model",
                            "llama3.2",
                            "--endpoint",
                            "http://localhost:11434",
                            "--output",
                            str(output),
                        ]
                    )

            self.assertEqual(return_code, 0)
            evidence = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(evidence["result"], "passed")
            self.assertEqual(evidence["endpoint"], "http://localhost:11434")
            environment = run.call_args.kwargs["env"]
            self.assertEqual(environment["ITIRF_LIVE_PROVIDERS"], "ollama")
            self.assertNotIn("OPENAI_API_KEY", evidence)


if __name__ == "__main__":
    unittest.main()