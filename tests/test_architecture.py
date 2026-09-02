import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_STAGES = (
    "input_validation",
    "spelling_normalization",
    "grammar_rewrite",
    "semantic_equivalence",
    "extraction",
    "normalization",
    "suggestion_generation",
    "domain_ranking",
    "journey_ranking",
    "ambiguity_evaluation",
    "confidence_evaluation",
    "policy_decision",
    "journey_expansion",
    "output_validation",
)


class ArchitectureGuardTests(unittest.TestCase):
    def test_kernel_does_not_import_outer_adapters(self) -> None:
        forbidden = ("itirf.adapters", "itirf.framework", "itirf.review")
        violations = []
        for path in (ROOT / "src" / "itirf" / "kernel").glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                for name in names:
                    if name.startswith(forbidden):
                        violations.append(f"{path.name}: {name}")
        self.assertEqual(violations, [])

    def test_canonical_stage_order_is_explicit_in_pipeline(self) -> None:
        source = (ROOT / "src" / "itirf" / "pipeline.py").read_text(encoding="utf-8")
        positions = [source.index(f'stage="{stage}"') for stage in EXPECTED_STAGES]
        self.assertEqual(positions, sorted(positions))


if __name__ == "__main__":
    unittest.main()