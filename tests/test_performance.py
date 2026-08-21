import unittest
from pathlib import Path

from itirf import IntentFrameworkBuilder, load_domain_pack, load_policy_pack
from itirf.adapters import RecordedFixtureProvider
from itirf.benchmark import benchmark_framework


ROOT = Path(__file__).resolve().parents[1]


class PerformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        packs = tuple(
            load_domain_pack(path)
            for path in sorted((ROOT / "domains").iterdir())
            if path.is_dir()
        )
        cls.inputs = tuple(fixture.text for pack in packs for fixture in pack.fixtures)
        payloads = {
            fixture.text: {
                "intent_mode": fixture.intent_mode.value,
                "business_action": fixture.business_action,
                "business_object": fixture.business_object,
                "confidence": 0.95,
            }
            for pack in packs
            for fixture in pack.fixtures
        }
        builder = IntentFrameworkBuilder().with_provider(
            RecordedFixtureProvider(payloads, name="benchmark-recorded")
        )
        for pack in packs:
            builder.add_domain_pack(pack)
        cls.framework = builder.with_policy(
            load_policy_pack(ROOT / "policies" / "default" / "policy.json")
        ).build()

    def test_serial_latency_baseline(self) -> None:
        report = benchmark_framework(
            self.framework, self.inputs, iterations=200, concurrency=1
        )

        self.assertEqual(report.failure_count, 0)
        self.assertLess(report.p95_latency_ms, 100.0)
        self.assertGreater(report.throughput_per_second, 20.0)

    def test_concurrent_load_baseline(self) -> None:
        report = benchmark_framework(
            self.framework, self.inputs, iterations=400, concurrency=16
        )

        self.assertEqual(report.failure_count, 0)
        self.assertLess(report.p95_latency_ms, 250.0)
        self.assertGreater(report.throughput_per_second, 20.0)


if __name__ == "__main__":
    unittest.main()