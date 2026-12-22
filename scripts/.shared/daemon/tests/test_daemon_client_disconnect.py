"""Tests that a dashboard client dropping mid-response never raises out of the handler.

Why: closing or reloading a dashboard tab aborts the socket (WinError 10053), and the
write in ``_Handler._serve`` used to raise out of the handler thread, printing a full
traceback into the helper log. The response must be dropped quietly instead.
"""
from __future__ import annotations

import sys
from pathlib import Path

_SHARED = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_SHARED / "i18n" / "tests"), str(_SHARED / "hub" / "tests")]
import _isolation  # noqa: E402,F401
import _hub_env  # noqa: E402,F401  (after _isolation)
import _daemon_env  # noqa: E402,F401

import io  # noqa: E402
import unittest  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from daemon import server  # noqa: E402


class _BrokenWriter(io.BytesIO):
    """A response stream whose peer has gone: every write raises the configured error."""

    def __init__(self, exc: Exception):
        super().__init__()
        self._exc = exc

    def write(self, data):  # noqa: D401 - stream signature
        # Simulates the socket abort that happens when the client disconnects.
        raise self._exc


def _handler(exc: Exception) -> "server._Handler":
    """Build a handler without a socket, wired to an app that answers 200 and a dead peer."""
    h = server._Handler.__new__(server._Handler)
    h.command, h.path = "GET", "/x"
    h.request_version = "HTTP/1.1"
    h.requestline = "GET /x HTTP/1.1"
    h.client_address = ("127.0.0.1", 1)
    h.headers = {}
    h.rfile = io.BytesIO()
    h.wfile = _BrokenWriter(exc)
    h.server = SimpleNamespace(app=SimpleNamespace(handle=lambda req: server.Response(200, b"ok", "text/plain", {})))
    return h


class ClientDisconnectTests(unittest.TestCase):
    def test_disconnect_errors_are_swallowed(self) -> None:
        """Each disconnect error type is dropped quietly, not raised into the server thread."""
        for exc in (ConnectionAbortedError(10053, "aborted"), ConnectionResetError(), BrokenPipeError()):
            with self.subTest(exc=type(exc).__name__):
                h = _handler(exc)
                h._serve()  # must not raise

    def test_other_errors_still_raise(self) -> None:
        """Only disconnects are swallowed; a real bug must stay visible."""
        h = _handler(RuntimeError("boom"))
        with self.assertRaises(RuntimeError):
            h._serve()


if __name__ == "__main__":
    unittest.main()
