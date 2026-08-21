import json
import socket
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

from itirf.adapters.openai_provider import UrllibJsonTransport
from itirf.ports import (
    MalformedProviderOutputError,
    ProviderAuthenticationError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)


class ScenarioHandler(BaseHTTPRequestHandler):
    status: ClassVar[int] = 200
    body: ClassVar[bytes] = b"{}"
    delay: ClassVar[float] = 0.0
    response_headers: ClassVar[dict[str, str]] = {}
    authorization: ClassVar[str | None] = None

    def do_POST(self) -> None:
        type(self).authorization = self.headers.get("Authorization")
        content_length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(content_length)
        if type(self).delay:
            time.sleep(type(self).delay)
        self.send_response(type(self).status)
        for key, value in type(self).response_headers.items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(type(self).body)
        except OSError:
            pass

    def log_message(self, format: str, *args: object) -> None:
        pass


class ProviderNetworkTests(unittest.TestCase):
    def setUp(self) -> None:
        ScenarioHandler.status = 200
        ScenarioHandler.body = b'\x7b"ok": true\x7d'
        ScenarioHandler.delay = 0.0
        ScenarioHandler.response_headers = {}
        ScenarioHandler.authorization = None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), ScenarioHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/test"
        self.transport = UrllibJsonTransport()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def post(self, timeout: float = 1.0) -> object:
        return self.transport.post_json(
            self.url,
            {"Authorization": "Bearer test-secret"},
            {"test": True},
            timeout,
        )

    def test_real_transport_posts_json_and_headers(self) -> None:
        self.assertEqual(self.post(), {"ok": True})
        self.assertEqual(ScenarioHandler.authorization, "Bearer test-secret")

    def test_authentication_failure_is_not_retryable(self) -> None:
        ScenarioHandler.status = 401

        with self.assertRaises(ProviderAuthenticationError) as context:
            self.post()

        self.assertFalse(context.exception.retryable)
        self.assertNotIn("test-secret", str(context.exception))

    def test_rate_limit_preserves_retry_after(self) -> None:
        ScenarioHandler.status = 429
        ScenarioHandler.response_headers = {"Retry-After": "2.5"}

        with self.assertRaises(ProviderRateLimitError) as context:
            self.post()

        self.assertTrue(context.exception.retryable)
        self.assertEqual(context.exception.retry_after, 2.5)

    def test_server_error_is_retryable_unavailability(self) -> None:
        ScenarioHandler.status = 503

        with self.assertRaises(ProviderUnavailableError) as context:
            self.post()

        self.assertTrue(context.exception.retryable)

    def test_timeout_is_retryable_unavailability(self) -> None:
        ScenarioHandler.delay = 0.2

        with self.assertRaises(ProviderUnavailableError):
            self.post(timeout=0.02)

    def test_malformed_json_is_typed(self) -> None:
        ScenarioHandler.body = b"not-json"

        with self.assertRaises(MalformedProviderOutputError):
            self.post()

    def test_connection_refused_is_retryable(self) -> None:
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()

        with self.assertRaises(ProviderUnavailableError):
            self.transport.post_json(
                f"http://127.0.0.1:{port}/test", {}, {}, 0.1
            )


if __name__ == "__main__":
    unittest.main()