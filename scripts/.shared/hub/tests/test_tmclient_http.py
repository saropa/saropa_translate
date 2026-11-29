"""Loopback HTTP transport and service discovery of the translation memory client (WS12 task 1).

Why these tests: the transport is the security edge between the hub and the
service (tm/API.md "Transport"). It must send only to ``127.0.0.1``, put
the token in its header and never in a URL, an error or a repr, turn a
missing or crashed service into a loud ``TmUnavailable``, and refuse a
discovery file that is damaged or speaks another API version. A fake
connection stands in for ``http.client`` because hub tests block sockets.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Cache isolation first (repo rule), then the hub test environment.
_SHARED = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SHARED / "i18n" / "tests"))
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)

import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from _tmclient_fake import FAKE_TOKEN, FakeConnection, FakeTmService  # noqa: E402

from hub.memory import tm_client as tc  # noqa: E402

PORT = 47123


class TransportTests(unittest.TestCase):
    """HttpTransport over the fake connection."""

    def setUp(self):
        """A fake service behind a fake connection."""
        self.service = FakeTmService()
        self.conn = FakeConnection(self.service)
        self.transport = tc.HttpTransport(PORT, FAKE_TOKEN, connection_factory=self.conn.factory)

    def test_request_shape(self):
        """POST /v1/<call> to 127.0.0.1 with Host, JSON body and the token header."""
        tc.TmClient(self.transport).health()
        self.assertEqual((self.conn.host, self.conn.port), ("127.0.0.1", PORT))
        sent = self.conn.sent[-1]
        self.assertEqual(sent["method"], "POST")
        self.assertEqual(sent["url"], "/v1/health")
        self.assertEqual(sent["headers"]["Host"], f"127.0.0.1:{PORT}")
        self.assertEqual(sent["headers"][tc.TOKEN_HEADER], FAKE_TOKEN)
        self.assertEqual(json.loads(sent["body"]), {})
        self.assertNotIn(FAKE_TOKEN, sent["url"])
        self.assertTrue(self.conn.closed)

    def test_full_round_trip_over_http(self):
        """put then lookup through the HTTP envelope."""
        client = tc.TmClient(self.transport)
        client.put(tc.PutRequest(source_text="Cancel", context_key="default", locale="fr", value="Annuler",
                                 status="validated", project="app_a", resource="r.arb", key="cancel",
                                 validator_version="3", actor="pipeline"))
        hit = client.lookup(tc.source_hash("Cancel"), "default", "fr", project="app_b").hit
        self.assertEqual(hit.value, "Annuler")

    def test_wrong_token_is_refused_loudly(self):
        """The service's 401 becomes TmRefused; the token is in no message."""
        transport = tc.HttpTransport(PORT, "x" * 40, connection_factory=self.conn.factory)
        with self.assertRaises(tc.TmRefused) as caught:
            transport.call("health", {})
        self.assertEqual(caught.exception.code, "unauthorized")
        self.assertNotIn(FAKE_TOKEN, str(caught.exception))

    def test_service_down_is_unavailable(self):
        """A refused connection is TmUnavailable, never 'no hit'."""
        conn = FakeConnection(self.service, error=ConnectionRefusedError("refused"))
        transport = tc.HttpTransport(PORT, FAKE_TOKEN, connection_factory=conn.factory)
        with self.assertRaises(tc.TmUnavailable) as caught:
            tc.TmClient(transport).lookup(tc.source_hash("x"), "default", "de", project="a")
        self.assertNotIn(FAKE_TOKEN, str(caught.exception))

    def test_oversize_answer(self):
        """An answer over MAX_RESPONSE is refused, not parsed."""
        self.service.override["health"] = (200, b" " * (tc.MAX_RESPONSE + 1))
        with self.assertRaises(tc.TmProtocolError):
            self.transport.call("health", {})

    def test_unknown_call_not_sent(self):
        """Only the six calls exist."""
        with self.assertRaises(tc.TmBadRequest):
            self.transport.call("drop_table", {})
        self.assertEqual(self.conn.sent, [])

    def test_repr_hides_token(self):
        """A logged transport leaks nothing."""
        self.assertNotIn(FAKE_TOKEN, repr(self.transport))

    def test_bad_port_and_short_token(self):
        """The transport refuses a port out of range and a short token."""
        for port, token in ((0, FAKE_TOKEN), (70000, FAKE_TOKEN), (True, FAKE_TOKEN), (PORT, "short")):
            with self.assertRaises(tc.TmBadRequest):
                tc.HttpTransport(port, token)


class ConnectTests(unittest.TestCase):
    """Discovery through tm.service.json in the hub folder."""

    def setUp(self):
        """A temp hub folder."""
        self._tmp = tempfile.TemporaryDirectory(prefix="saropa_tm_connect_test_")
        self.root = Path(self._tmp.name)
        self.conn = FakeConnection(FakeTmService())

    def tearDown(self):
        """Remove the temp folder."""
        self._tmp.cleanup()

    def write(self, data) -> None:
        """Write the discovery file."""
        (self.root / tc.SERVICE_FILE).write_text(json.dumps(data) if not isinstance(data, str) else data,
                                                 encoding="utf-8")

    def good(self, **changes) -> dict:
        """A valid discovery record, changed."""
        return {"schema": tc.SERVICE_SCHEMA, "api": 1, "port": PORT, "token": FAKE_TOKEN, "pid": 1234,
                "started_at": "2026-12-01T10:00:00Z", **changes}

    def test_not_running(self):
        """No file: the service is not running, and the message says how to start it."""
        with self.assertRaises(tc.TmUnavailable) as caught:
            tc.connect(self.root, connection_factory=self.conn.factory)
        self.assertIn("saropa_tm serve", str(caught.exception))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_connects(self):
        """A valid file gives a working client."""
        self.write(self.good())
        client = tc.connect(self.root, connection_factory=self.conn.factory)
        self.assertEqual(client.health().api, 1)

    def test_refused_records(self):
        """Damaged JSON, wrong schema, other API, bad port, short token: all unavailable, token unprinted."""
        for data in ("{not json", self.good(schema="tm-service.v0"), self.good(api=2), self.good(port="80"),
                     self.good(token="short")):
            self.write(data)
            with self.assertRaises(tc.TmUnavailable) as caught:
                tc.connect(self.root, connection_factory=self.conn.factory)
            self.assertNotIn(FAKE_TOKEN, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
