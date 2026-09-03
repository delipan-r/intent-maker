import argparse
import contextlib
import io
import re
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from itirf.cli import build_parser


ROOT = Path(__file__).resolve().parents[1]


class ReadmeConformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.readme = (ROOT / "README.md").read_text(encoding="utf-8")
        cls.configuration = tomllib.loads(
            (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        )

    def test_version_badge_matches_package_metadata(self) -> None:
        version = self.configuration["project"]["version"]
        self.assertIn(f"badge/version-{version}-", self.readme)
        self.assertIn(f"IntentMaker `{version}`", self.readme)

    def test_all_optional_extras_are_documented(self) -> None:
        extras = self.configuration["project"]["optional-dependencies"]
        for extra in extras:
            with self.subTest(extra=extra):
                self.assertRegex(self.readme, rf"\| `{re.escape(extra)}` \|")

    def test_cli_overview_matches_registered_commands(self) -> None:
        parser = build_parser()
        subparsers = next(
            action
            for action in parser._actions
            if isinstance(action, argparse._SubParsersAction)
        )
        overview = self.readme.split("## CLI Overview", 1)[1].split("\n## ", 1)[0]
        for command in subparsers.choices:
            with self.subTest(command=command):
                self.assertIn(f"`{command}`", overview)
        self.assertNotIn("resolve", subparsers.choices)
        self.assertIn("There is no `itirf resolve` command", overview)

    def test_unreleased_automation_api_is_labeled_upcoming(self) -> None:
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        unreleased = changelog.split("## Unreleased", 1)[1].split("\n## ", 1)[0]
        self.assertIn("AutomationBrief", unreleased)
        upcoming = self.readme.split("## Upcoming Automation Integration", 1)[1]
        self.assertIn("unreleased development", upcoming)
        self.assertIn("create_automation_brief", upcoming)

    def test_sdk_example_executes(self) -> None:
        section = self.readme.split("## SDK Example", 1)[1].split("\n## ", 1)[0]
        match = re.search(r"```python\n(?P<code>.*?)\n```", section, re.DOTALL)
        self.assertIsNotNone(match)
        output = io.StringIO()
        with mock.patch.object(Path, "cwd", return_value=ROOT):
            with contextlib.redirect_stdout(output):
                exec(compile(match.group("code"), "README.md", "exec"), {})  # type: ignore[union-attr]
        rendered = output.getvalue()
        self.assertIn("status:", rendered)
        self.assertIn("human review required:", rendered)


if __name__ == "__main__":
    unittest.main()