import unittest

from itirf import (
    ClientEventSink,
    ExtractedIntent,
    InMemoryEventSink,
    IntentFrameworkBuilder,
    IntentMode,
    ObservabilityEvent,
    ResolutionContext,
    ResolutionRequest,
)
from tests.test_framework import StaticProvider
from tests.support import TEST_INSURANCE_PACK


INSURANCE_DOMAIN_PACK = TEST_INSURANCE_PACK


class ObservabilityTests(unittest.TestCase):
    def framework(self, sink, maximum=1000):
        provider = StaticProvider(
            ExtractedIntent("fixture", IntentMode.HIGH_LEVEL_JOURNEY, "submit", "claim", confidence=0.95)
        )
        return (
            IntentFrameworkBuilder()
            .with_provider(provider)
            .add_domain_pack(INSURANCE_DOMAIN_PACK)
            .with_event_sink(sink)
            .with_max_input_length(maximum)
            .build()
        )

    def test_emits_redacted_resolution_lifecycle(self) -> None:
        sink = InMemoryEventSink()
        self.framework(sink).resolve_request(
            ResolutionRequest(
                "Verify insurance claim submission",
                context=ResolutionContext(request_id="request-1"),
            )
        )
        self.assertEqual(
            tuple(event.name for event in sink.events()),
            ("resolution.started", "resolution.completed"),
        )
        self.assertNotIn("Verify insurance", repr(sink.events()))

    def test_rejects_oversized_input_before_provider(self) -> None:
        with self.assertRaisesRegex(ValueError, "maximum length"):
            self.framework(InMemoryEventSink(), maximum=3).resolve("long")

    def test_event_rejects_sensitive_attribute_names(self) -> None:
        with self.assertRaisesRegex(ValueError, "sensitive"):
            ObservabilityEvent("bad", (("api_key", "secret"),))
        with self.assertRaisesRegex(ValueError, "control"):
            ObservabilityEvent(
                "resolution.completed",
                (("request_id", "request-1\nforged"),),
            )
        with self.assertRaisesRegex(ValueError, "unsupported"):
            ObservabilityEvent("bad", (("password", "secret"),))

    def test_client_sink_rejects_missing_and_foreign_client_events(self) -> None:
        delegate = InMemoryEventSink()
        sink = ClientEventSink("client-a", delegate)
        sink.emit(
            ObservabilityEvent(
                "resolution.completed",
                (("client_identifier", "client-a"),),
            )
        )
        self.assertEqual(len(delegate.events()), 1)
        for attributes in (
            (),
            (("client_identifier", "client-b"),),
        ):
            with self.subTest(attributes=attributes):
                with self.assertRaises(PermissionError):
                    sink.emit(ObservabilityEvent("resolution.completed", attributes))

    def test_bound_framework_requires_matching_client_sink(self) -> None:
        provider = StaticProvider(
            ExtractedIntent(
                "fixture",
                IntentMode.HIGH_LEVEL_JOURNEY,
                "submit",
                "claim",
                confidence=0.95,
            )
        )
        builder = (
            IntentFrameworkBuilder()
            .with_provider(provider)
            .add_domain_pack(INSURANCE_DOMAIN_PACK)
            .with_client_identifier("client-a")
        )
        with self.assertRaisesRegex(ValueError, "client event sink"):
            builder.with_event_sink(InMemoryEventSink()).build()
        framework = builder.with_event_sink(
            ClientEventSink("client-a", InMemoryEventSink())
        ).build()
        self.assertIsNotNone(framework)


if __name__ == "__main__":
    unittest.main()